# Your data model goes here. Designing it is part of the assignment.
from django.db import models


class ImportBatch(models.Model):
    STATUS_CHOICES = [
        ("processing", "Processing"),
        ("completed", "Completed"),
        ("failed", "Failed"),
    ]
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="processing")
    total_reviews = models.IntegerField(default=0)
    processed_reviews = models.IntegerField(default=0)
    error_message = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)


class Review(models.Model):
    review_id = models.CharField(max_length=50, unique=True, db_index=True)
    date = models.DateField(db_index=True)
    city = models.CharField(max_length=100, db_index=True)
    platform = models.CharField(max_length=50, db_index=True)
    rating = models.IntegerField(db_index=True)
    review_text = models.TextField()
    is_processed = models.BooleanField(default=False, db_index=True)

    class Meta:
        ordering = ["-date", "review_id"]


class ReviewTheme(models.Model):
    SENTIMENT_CHOICES = [
        ("positive", "Positive"),
        ("negative", "Negative"),
        ("neutral", "Neutral"),
    ]
    review = models.ForeignKey(Review, on_delete=models.CASCADE, related_name="themes")
    theme = models.CharField(max_length=120, db_index=True)
    sub_theme = models.CharField(max_length=120, db_index=True)
    sentiment = models.CharField(max_length=20, choices=SENTIMENT_CHOICES, db_index=True)

    class Meta:
        indexes = [
            models.Index(fields=["theme", "sub_theme", "sentiment"]),
        ]