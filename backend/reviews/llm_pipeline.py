import json
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from django.db import close_old_connections
from django.db.models import Count, Q
from google import genai
from google.genai import types
from .models import ImportBatch, Review, ReviewTheme

BATCH_SIZE = 25

SYSTEM_PROMPT = """You are an expert product analyst categorizing food-delivery app reviews for Zesto.
For each review, extract ALL distinct topics mentioned.
Rules:
1. A review can have 1 or multiple themes (e.g. cold food + rude rider -> 2 entries).
2. Assign a concise, high-level `theme` (e.g., Delivery, Food Quality, Order Accuracy, App Experience, Customer Support, Pricing & Offers, Packaging, Hygiene & Safety, or any NEW emerging theme you discover in the data) and a specific `sub_theme` (e.g., Delivery Time, Rider Behavior, Taste, Portion Size, Missing Items, Search & Navigation, Payments, Refunds, Promo Codes, etc.). Keep naming consistent across reviews.
3. If a review has no meaningful feedback (e.g. "ok", "good", "👍", "asdf", single punctuation), output exactly one entry: theme="NONE", sub_theme="NONE", sentiment="neutral".
4. `sentiment` MUST be strictly one of: "positive", "negative", "neutral".
Return a JSON array matching the requested schema."""


def _get_client():
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    return genai.Client(api_key=api_key)


def _classify_batch_llm(client, model_name, reviews_batch):
    payload = [
        {"review_id": r.review_id, "rating": r.rating, "text": r.review_text}
        for r in reviews_batch
    ]
    prompt = f"Classify these {len(payload)} reviews:\n{json.dumps(payload, ensure_ascii=False)}"

    response_schema = {
        "type": "ARRAY",
        "items": {
            "type": "OBJECT",
            "properties": {
                "review_id": {"type": "STRING"},
                "labels": {
                    "type": "ARRAY",
                    "items": {
                        "type": "OBJECT",
                        "properties": {
                            "theme": {"type": "STRING"},
                            "sub_theme": {"type": "STRING"},
                            "sentiment": {
                                "type": "STRING",
                                "enum": ["positive", "negative", "neutral"],
                            },
                        },
                        "required": ["theme", "sub_theme", "sentiment"],
                    },
                },
            },
            "required": ["review_id", "labels"],
        },
    }

    resp = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            response_mime_type="application/json",
            response_schema=response_schema,
            temperature=0.1,
        ),
    )
    return json.loads(resp.text)


def _fallback_classify(review):
    text = (review.review_text or "").strip().lower()
    alnum = re.sub(r"[^a-z0-9]", "", text)
    if len(alnum) <= 3 or alnum in {"ok", "okay", "good", "nice", "bad", "fine", "asdf", "test"}:
        return [{"theme": "NONE", "sub_theme": "NONE", "sentiment": "neutral"}]

    sentiment = "positive" if review.rating >= 4 else ("negative" if review.rating <= 2 else "neutral")
    themes = []
    if any(w in text for w in ["late", "delay", "time", "rider", "delivery", "cold"]):
        themes.append({"theme": "Delivery", "sub_theme": "Delivery Time", "sentiment": sentiment})
    if any(w in text for w in ["food", "taste", "stale", "portion", "spicy", "fresh"]):
        themes.append({"theme": "Food Quality", "sub_theme": "Taste", "sentiment": sentiment})
    if any(w in text for w in ["missing", "wrong", "item", "order"]):
        themes.append({"theme": "Order Accuracy", "sub_theme": "Missing Items", "sentiment": sentiment})
    if any(w in text for w in ["app", "crash", "pay", "payment", "search", "ui", "map"]):
        themes.append({"theme": "App Experience", "sub_theme": "Usability", "sentiment": sentiment})
    if any(w in text for w in ["refund", "support", "chat", "ticket", "help"]):
        themes.append({"theme": "Customer Support", "sub_theme": "Refunds", "sentiment": sentiment})
    if not themes:
        themes.append({"theme": "General Feedback", "sub_theme": "Overall Experience", "sentiment": sentiment})
    return themes


def process_batch_worker(batch_id):
    close_old_connections()
    batch = ImportBatch.objects.get(id=batch_id)
    reviews = list(Review.objects.filter(is_processed=False).order_by("id"))
    client = _get_client()
    model_name = os.environ.get("LLM_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"

    chunks = [reviews[i : i + BATCH_SIZE] for i in range(0, len(reviews), BATCH_SIZE)]

    def handle_chunk(chunk):
        close_old_connections()
        results_map = {}
        if client:
            try:
                parsed = _classify_batch_llm(client, model_name, chunk)
                for item in parsed:
                    results_map[item["review_id"]] = item.get("labels", [])
            except Exception:
                results_map = {}

        theme_objs = []
        processed_ids = []
        for rev in chunk:
            labels = results_map.get(rev.review_id)
            if not labels:
                labels = _fallback_classify(rev)
            for lbl in labels:
                t = (lbl.get("theme") or "NONE").strip() or "NONE"
                st = (lbl.get("sub_theme") or "NONE").strip() or "NONE"
                s = (lbl.get("sentiment") or "neutral").strip().lower()
                if s not in {"positive", "negative", "neutral"}:
                    s = "neutral"
                if t.upper() == "NONE":
                    t, st, s = "NONE", "NONE", "neutral"
                theme_objs.append(
                    ReviewTheme(review=rev, theme=t, sub_theme=st, sentiment=s)
                )
            processed_ids.append(rev.id)

        ReviewTheme.objects.bulk_create(theme_objs)
        Review.objects.filter(id__in=processed_ids).update(is_processed=True)
        return len(processed_ids)

    try:
        with ThreadPoolExecutor(max_workers=4) as executor:
            for count in executor.map(handle_chunk, chunks):
                batch.processed_reviews += count
                batch.save(update_fields=["processed_reviews"])
        batch.status = "completed"
        batch.save(update_fields=["status"])
    except Exception as exc:
        batch.status = "failed"
        batch.error_message = str(exc)
        batch.save(update_fields=["status", "error_message"])
    finally:
        close_old_connections()


def trigger_background_classification(batch_id):
    t = threading.Thread(target=process_batch_worker, args=(batch_id,), daemon=True)
    t.start()


def answer_question_from_db(question: str):
    total_reviews = Review.objects.count()
    if total_reviews == 0:
        return {
            "answer": "No reviews have been imported yet, so I cannot answer this question from the database.",
            "evidence_review_ids": [],
        }

    theme_stats = list(
        ReviewTheme.objects.exclude(theme="NONE")
        .values("theme", "sub_theme")
        .annotate(
            total=Count("id"),
            positive=Count("id", filter=Q(sentiment="positive")),
            negative=Count("id", filter=Q(sentiment="negative")),
            neutral=Count("id", filter=Q(sentiment="neutral")),
        )
        .order_by("-total")
    )
    city_stats = list(
        Review.objects.values("city").annotate(count=Count("id")).order_by("-count")
    )
    platform_stats = list(
        Review.objects.values("platform").annotate(count=Count("id")).order_by("-count")
    )

    client = _get_client()
    if not client:
        top = theme_stats[0] if theme_stats else None
        if not top:
            return {"answer": "No themes available yet.", "evidence_review_ids": []}
        sample_ids = list(
            ReviewTheme.objects.filter(theme=top["theme"])
            .values_list("review__review_id", flat=True)[:5]
        )
        return {
            "answer": f"LLM key is not configured, but from exact database counts across {total_reviews} reviews, the top theme is {top['theme']} ({top['sub_theme']}) with {top['total']} mentions ({top['positive']} positive, {top['negative']} negative).",
            "evidence_review_ids": sample_ids,
        }

    model_name = os.environ.get("LLM_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"

    # Step 1: Ask LLM which filter parameters to query from DB
    filter_schema = {
        "type": "OBJECT",
        "properties": {
            "can_answer": {"type": "BOOLEAN"},
            "theme_keyword": {"type": "STRING"},
            "city": {"type": "STRING"},
            "platform": {"type": "STRING"},
            "sentiment": {"type": "STRING"},
        },
        "required": ["can_answer"],
    }
    plan_prompt = f"""Database aggregates:
Total reviews: {total_reviews}
Themes/Sub-themes: {json.dumps(theme_stats)}
Cities: {json.dumps(city_stats)}
Platforms: {json.dumps(platform_stats)}

User question: "{question}"
Determine if this question can be answered from Zesto app review data (theme counts, sentiments, cities, platforms, ratings, review texts). If yes, extract optional exact filters (theme_keyword, city, platform, sentiment) to fetch supporting evidence reviews."""

    plan_resp = client.models.generate_content(
        model=model_name,
        contents=plan_prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=filter_schema,
            temperature=0,
        ),
    )
    plan = json.loads(plan_resp.text)
    if not plan.get("can_answer", False):
        return {
            "answer": "The imported review dataset does not contain information to answer that question.",
            "evidence_review_ids": [],
        }

    qs = ReviewTheme.objects.select_related("review").exclude(theme="NONE")
    if plan.get("theme_keyword"):
        kw = plan["theme_keyword"]
        qs = qs.filter(Q(theme__icontains=kw) | Q(sub_theme__icontains=kw))
    if plan.get("city"):
        qs = qs.filter(review__city__iexact=plan["city"])
    if plan.get("platform"):
        qs = qs.filter(review__platform__iexact=plan["platform"])
    if plan.get("sentiment") in {"positive", "negative", "neutral"}:
        qs = qs.filter(sentiment=plan["sentiment"])

    matched_count = qs.values("review_id").distinct().count()
    pos_count = qs.filter(sentiment="positive").values("review_id").distinct().count()
    neg_count = qs.filter(sentiment="negative").values("review_id").distinct().count()
    evidence = list(qs.order_by("-review__date")[:8])
    evidence_ids = list(dict.fromkeys(e.review.review_id for e in evidence))
    evidence_texts = [
        f"[{e.review.review_id}] ({e.review.city}, {e.review.platform}, {e.review.rating}★, {e.theme}/{e.sub_theme}, {e.sentiment}): {e.review.review_text}"
        for e in evidence
    ]

    synth_prompt = f"""Answer the user's question concisely using ONLY these exact database-computed statistics and evidence reviews. Never invent or estimate numbers.
Question: {question}
Exact DB Aggregates:
- Total reviews in DB: {total_reviews}
- Matching reviews for this filter: {matched_count} (Positive: {pos_count}, Negative: {neg_count})
- Breakdown by theme/sub-theme: {json.dumps(theme_stats)}
- Breakdown by city: {json.dumps(city_stats)}
- Breakdown by platform: {json.dumps(platform_stats)}
Sample matching reviews:
{chr(10).join(evidence_texts)}"""

    final_resp = client.models.generate_content(
        model=model_name,
        contents=synth_prompt,
        config=types.GenerateContentConfig(temperature=0.1),
    )
    return {
        "answer": final_resp.text.strip(),
        "evidence_review_ids": evidence_ids,
    }