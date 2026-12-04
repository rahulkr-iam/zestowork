import io
from unittest.mock import patch
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient
from .models import ImportBatch, Review, ReviewTheme


class ReviewInsightsTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.sample_csv = (
            "review_id,date,city,platform,rating,review_text\n"
            'TST-001,2026-08-01,Delhi,android,1,"Food arrived cold and rider was rude"\n'
            'TST-002,2026-08-02,Mumbai,ios,5,"ok"\n'
        )

    @patch("reviews.views.trigger_background_classification")
    def test_import_and_export_lifecycle(self, mock_trigger):
        csv_file = SimpleUploadedFile("reviews.csv", self.sample_csv.encode("utf-8"), content_type="text/csv")
        res = self.client.post("/api/import", {"file": csv_file}, format="multipart")
        self.assertEqual(res.status_code, 201)
        self.assertEqual(Review.objects.count(), 2)
        mock_trigger.assert_called_once()

        # While processing, export must return 202 (non-200)
        export_pending = self.client.get("/api/export/labels.csv")
        self.assertEqual(export_pending.status_code, 202)

        # Simulate completion
        r1 = Review.objects.get(review_id="TST-001")
        r2 = Review.objects.get(review_id="TST-002")
        ReviewTheme.objects.create(review=r1, theme="Delivery", sub_theme="Delivery Time", sentiment="negative")
        ReviewTheme.objects.create(review=r1, theme="Delivery", sub_theme="Rider Behavior", sentiment="negative")
        ReviewTheme.objects.create(review=r2, theme="NONE", sub_theme="NONE", sentiment="neutral")
        Review.objects.update(is_processed=True)
        ImportBatch.objects.update(status="completed", processed_reviews=2)

        export_done = self.client.get("/api/export/labels.csv")
        self.assertEqual(export_done.status_code, 200)
        lines = export_done.content.decode("utf-8").strip().splitlines()
        self.assertEqual(lines[0], "review_id,theme,sub_theme,sentiment")
        self.assertEqual(len(lines), 4)
        self.assertIn("TST-002,NONE,NONE,neutral", lines)