import csv
import io
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from cloudrun.app import app, in_collection_window, normalize_existing_row, serialize_csv


class CollectionWindowTests(unittest.TestCase):
    def test_window_in_eastern_daylight_time(self):
        self.assertFalse(in_collection_window(datetime(2026, 8, 29, 8, 45, tzinfo=timezone.utc)))
        self.assertTrue(in_collection_window(datetime(2026, 8, 29, 9, 0, tzinfo=timezone.utc)))
        self.assertTrue(in_collection_window(datetime(2026, 8, 30, 0, 45, tzinfo=timezone.utc)))
        self.assertFalse(in_collection_window(datetime(2026, 8, 30, 1, 0, tzinfo=timezone.utc)))


class CsvTests(unittest.TestCase):
    def test_old_rows_gain_a_unique_scheduled_timestamp(self):
        row = normalize_existing_row({"timestamp_utc": "2026-08-20T13:54:14Z", "direction": "x"})
        self.assertEqual(row["scheduled_timestamp_utc"], "2026-08-20T13:54:14Z")

    def test_serialization_has_scheduled_timestamp(self):
        text = serialize_csv(
            [
                {
                    "scheduled_timestamp_utc": "2026-08-29T13:00:00Z",
                    "timestamp_utc": "2026-08-29T13:00:05Z",
                    "direction": "brookline_to_chatham",
                }
            ]
        )
        row = next(csv.DictReader(io.StringIO(text)))
        self.assertEqual(row["scheduled_timestamp_utc"], "2026-08-29T13:00:00Z")


class EndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_rejects_missing_scheduler_timestamp(self):
        response = self.client.post("/")
        self.assertEqual(response.status_code, 400)

    def test_rejects_non_quarter_hour(self):
        response = self.client.post("/", json={"scheduled_at": "2026-08-29T13:07:00Z"})
        self.assertEqual(response.status_code, 400)

    @patch("cloudrun.app.append_unique_rows", return_value=True)
    @patch("cloudrun.app.build_rows")
    def test_manual_scheduler_run_uses_its_quarter_hour(self, build_rows, append_rows):
        build_rows.return_value = [{"scheduled_timestamp_utc": "2026-08-30T11:45:00Z"}]
        with patch.dict(
            "os.environ",
            {"GOOGLE_MAPS_API_KEY": "test-key", "DATA_BUCKET": "test-bucket"},
        ):
            response = self.client.post(
                "/",
                headers={"X-CloudScheduler-ScheduleTime": "2026-08-30T11:46:22Z"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            build_rows.call_args.args[1].strftime("%Y-%m-%dT%H:%M:%SZ"),
            "2026-08-30T11:45:00Z",
        )
        append_rows.assert_called_once()

    def test_skips_outside_window_without_calling_maps(self):
        with patch("cloudrun.app.build_rows") as build_rows:
            response = self.client.post("/", json={"scheduled_at": "2026-08-29T08:45:00Z"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "skipped")
        build_rows.assert_not_called()


if __name__ == "__main__":
    unittest.main()
