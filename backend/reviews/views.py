import csv
import io
from datetime import datetime
from django.conf import settings
from django.db import connection, transaction
from django.db.models import Count, Q
from django.db.models.functions import TruncMonth
from django.http import HttpResponse
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from .llm_pipeline import answer_question_from_db, trigger_background_classification
from .models import ImportBatch, Review, ReviewTheme


@api_view(["GET"])
def health(request):
    connection.ensure_connection()
    return Response({"status": "ok", "llm_configured": settings.LLM_CONFIGURED})


@api_view(["POST"])
@parser_classes([MultiPartParser])
def import_reviews(request):
    uploaded_file = request.FILES.get("file")
    if not uploaded_file:
        return Response({"error": "Missing CSV file in 'file' field."}, status=status.HTTP_400_BAD_REQUEST)

    try:
        decoded = uploaded_file.read().decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(decoded))
    except Exception as exc:
        return Response({"error": f"Invalid CSV file: {exc}"}, status=status.HTTP_400_BAD_REQUEST)

    reviews_to_create = []
    for row in reader:
        rid = (row.get("review_id") or "").strip()
        if not rid:
            continue
        date_str = (row.get("date") or "").strip()
        parsed_date = datetime.strptime(date_str[:10], "%Y-%m-%d").date()
        reviews_to_create.append(
            Review(
                review_id=rid,
                date=parsed_date,
                city=(row.get("city") or "Unknown").strip(),
                platform=(row.get("platform") or "unknown").strip().lower(),
                rating=int(row.get("rating") or 0),
                review_text=(row.get("review_text") or "").strip(),
                is_processed=False,
            )
        )

    with transaction.atomic():
        ReviewTheme.objects.all().delete()
        Review.objects.all().delete()
        ImportBatch.objects.all().delete()
        Review.objects.bulk_create(reviews_to_create, batch_size=500)
        batch = ImportBatch.objects.create(
            status="processing",
            total_reviews=len(reviews_to_create),
            processed_reviews=0,
        )

    trigger_background_classification(batch.id)
    return Response(
        {
            "batch_id": batch.id,
            "imported": len(reviews_to_create),
            "status": "processing",
            "llm_configured": settings.LLM_CONFIGURED,
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["GET"])
def export_labels(request):
    batch = ImportBatch.objects.order_by("-id").first()
    if not batch:
        return Response({"status": "empty", "detail": "No reviews imported yet."}, status=status.HTTP_202_ACCEPTED)

    if batch.status != "completed" or Review.objects.filter(is_processed=False).exists():
        return Response(
            {
                "status": batch.status,
                "processed": batch.processed_reviews,
                "total": batch.total_reviews,
            },
            status=status.HTTP_202_ACCEPTED,
        )

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = 'attachment; filename="labels.csv"'
    writer = csv.writer(response)
    writer.writerow(["review_id", "theme", "sub_theme", "sentiment"])

    rows = (
        ReviewTheme.objects.select_related("review")
        .order_by("review__review_id", "id")
        .values_list("review__review_id", "theme", "sub_theme", "sentiment")
    )
    for r in rows:
        writer.writerow(r)

    return response


def _filtered_reviews(request):
    qs = Review.objects.all()
    city = request.GET.get("city")
    platform = request.GET.get("platform")
    month = request.GET.get("month")
    rating = request.GET.get("rating")

    if city:
        qs = qs.filter(city=city)
    if platform:
        qs = qs.filter(platform=platform)
    if month:
        qs = qs.filter(date__startswith=month)
    if rating:
        qs = qs.filter(rating=int(rating))
    return qs


@api_view(["GET"])
def insights_summary(request):
    batch = ImportBatch.objects.order_by("-id").first()
    reviews_qs = _filtered_reviews(request)
    total_reviews = reviews_qs.count()

    theme_qs = ReviewTheme.objects.filter(review__in=reviews_qs).exclude(theme="NONE")
    grouped = (
        theme_qs.values("theme", "sub_theme")
        .annotate(
            total=Count("review_id", distinct=True),
            positive=Count("review_id", filter=Q(sentiment="positive"), distinct=True),
            negative=Count("review_id", filter=Q(sentiment="negative"), distinct=True),
            neutral=Count("review_id", filter=Q(sentiment="neutral"), distinct=True),
        )
        .order_by("-total")
    )

    themes_map = {}
    for row in grouped:
        t_name = row["theme"]
        if t_name not in themes_map:
            themes_map[t_name] = {
                "theme": t_name,
                "total": 0,
                "positive": 0,
                "negative": 0,
                "neutral": 0,
                "sub_themes": [],
            }
        themes_map[t_name]["sub_themes"].append(row)

    # Recompute exact distinct review counts per parent theme
    parent_counts = (
        theme_qs.values("theme")
        .annotate(
            total=Count("review_id", distinct=True),
            positive=Count("review_id", filter=Q(sentiment="positive"), distinct=True),
            negative=Count("review_id", filter=Q(sentiment="negative"), distinct=True),
            neutral=Count("review_id", filter=Q(sentiment="neutral"), distinct=True),
        )
        .order_by("-total")
    )
    themes_list = []
    for p in parent_counts:
        entry = themes_map[p["theme"]]
        entry.update(p)
        themes_list.append(entry)

    # Trend over time (Chosen PM Feature: Monthly sentiment & issue velocity)
    monthly_trend = list(
        theme_qs.annotate(month=TruncMonth("review__date"))
        .values("month", "theme")
        .annotate(
            total=Count("review_id", distinct=True),
            negative=Count("review_id", filter=Q(sentiment="negative"), distinct=True),
            positive=Count("review_id", filter=Q(sentiment="positive"), distinct=True),
        )
        .order_by("month", "-total")
    )
    for m in monthly_trend:
        m["month"] = m["month"].strftime("%Y-%m") if m["month"] else ""

    all_reviews = Review.objects.all()
    cities = sorted(set(all_reviews.values_list("city", flat=True)))
    platforms = sorted(set(all_reviews.values_list("platform", flat=True)))
    months = sorted({d.strftime("%Y-%m") for d in all_reviews.values_list("date", flat=True)})

    return Response(
        {
            "llm_configured": settings.LLM_CONFIGURED,
            "batch": {
                "status": batch.status if batch else "empty",
                "processed": batch.processed_reviews if batch else 0,
                "total": batch.total_reviews if batch else 0,
            },
            "total_reviews": total_reviews,
            "themes": themes_list,
            "monthly_trend": monthly_trend,
            "filters": {
                "cities": cities,
                "platforms": platforms,
                "months": months,
            },
        }
    )


@api_view(["GET"])
def theme_reviews(request):
    reviews_qs = _filtered_reviews(request)
    theme = request.GET.get("theme")
    sub_theme = request.GET.get("sub_theme")
    sentiment = request.GET.get("sentiment")

    rt_qs = ReviewTheme.objects.select_related("review").filter(review__in=reviews_qs)
    if theme:
        rt_qs = rt_qs.filter(theme=theme)
    if sub_theme:
        rt_qs = rt_qs.filter(sub_theme=sub_theme)
    if sentiment:
        rt_qs = rt_qs.filter(sentiment=sentiment)

    seen = {}
    for rt in rt_qs.order_by("-review__date", "review__review_id")[:150]:
        r = rt.review
        if r.review_id not in seen:
            seen[r.review_id] = {
                "review_id": r.review_id,
                "date": str(r.date),
                "city": r.city,
                "platform": r.platform,
                "rating": r.rating,
                "review_text": r.review_text,
                "labels": list(
                    r.themes.values("theme", "sub_theme", "sentiment")
                ),
            }
    return Response({"reviews": list(seen.values())})


@api_view(["POST"])
def ask_reviews(request):
    question = (request.data.get("question") or "").strip()
    if not question:
        return Response({"error": "Question is required."}, status=status.HTTP_400_BAD_REQUEST)
    result = answer_question_from_db(question)
    return Response(result)