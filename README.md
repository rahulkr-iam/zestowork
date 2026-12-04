# Zesto Review Insights

A quick dashboard for Priya (PM at Zesto) to see what customers are talking about in weekly app-store reviews, check positive/negative splits, and read the exact reviews behind any number.

## How to Run

1. Copy `.env.example` to `.env` and paste your Gemini API key (the app still boots and uses basic keyword fallback rules if the key is left blank):
   ```bash
   cp .env.example .env

   Start everything with Docker Compose:

Bash
docker compose up --build
Open the UI at http://localhost:3000 (API runs on http://localhost:8000). Database migrations run automatically on startup.

Product Choices
Who it's for: Priya needs to triage hundreds of reviews a week without reading all of them, figure out what is broken, and verify real user complaints before pushing fixes to the roadmap.

The extra feature I added: Monthly Issue Velocity table plus a natural-language Ask bar (/api/ask). Seeing total counts is good, but Priya also needs to know if negative complaints in a category like Delivery or Payments are trending up or down month over month, or ask quick questions backed by actual DB counts.

What I left out: User login/auth, multi-workspace support, and historical CSV diffing—kept the scope focused so you can drop in a single CSV and get insights immediately.

Architecture
Models (backend/reviews/models.py):

ImportBatch — tracks background job status (processing, completed, failed) so GET /api/export/labels.csv returns 202 until labeling finishes.

Review — stores review_id, date, city, platform, rating, and review_text.

ReviewTheme — maps each review to one or more (theme, sub_theme, sentiment) tuples (or NONE for low-signal reviews like "ok").

Endpoints (backend/reviews/urls.py): GET /api/health, POST /api/import, GET /api/export/labels.csv, GET /api/insights (dashboard aggregates + monthly trend), GET /api/reviews (drill-down), and POST /api/ask.

Where theme-finding runs: POST /api/import saves the rows and kicks off a background ThreadPoolExecutor worker (backend/reviews/llm_pipeline.py) that sends batches of 25 reviews to Gemini with structured JSON output. Running it in the background avoids HTTP timeouts during 300-row imports, and themes are discovered dynamically from the text rather than hardcoded.

How Well It Works
Output from running python check_labels.py my_labels.csv on data/reviews.csv:

NONE                                 9  ->  NONE                      0.80

theme precision 0.48  recall 0.51  F1 0.50
sentiment accuracy 0.77 on 243 shared (review, theme) pairs
