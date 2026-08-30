"""Authenticated Cloud Run endpoint for scheduled Cape Traffic collection."""

from __future__ import annotations

import csv
import io
import os
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from flask import Flask, jsonify, request
from google.api_core.exceptions import NotFound, PreconditionFailed
from google.cloud import storage

from traffic import collect_direction_results, display_result

app = Flask(__name__)

EASTERN = ZoneInfo("America/New_York")
CSV_OBJECT = "travel_times.csv"
CSV_COLUMNS = [
    "scheduled_timestamp_utc",
    "timestamp_utc",
    "timestamp_eastern",
    "date_est",
    "time_est",
    "day_of_week",
    "direction",
    "duration_traffic_sec",
    "duration_static_sec",
    "distance_meters",
    "route",
]


def parse_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamp must include a timezone")
    return parsed.astimezone(timezone.utc).replace(microsecond=0)


def scheduled_time_from_request() -> datetime:
    scheduler_value = request.headers.get("X-CloudScheduler-ScheduleTime")
    value = scheduler_value
    if not value:
        payload = request.get_json(silent=True) or {}
        value = payload.get("scheduled_at")
    if not value:
        raise ValueError("missing Cloud Scheduler timestamp")

    scheduled = parse_timestamp(value)
    if scheduler_value:
        # Normal scheduled deliveries are already quarter-hour aligned. Manual
        # scheduler runs use their exact invocation second, so place those in
        # the corresponding quarter-hour slot.
        return scheduled.replace(minute=(scheduled.minute // 15) * 15, second=0)
    if scheduled.minute % 15 or scheduled.second:
        raise ValueError("scheduled timestamp must be on a 15-minute boundary")
    return scheduled


def in_collection_window(scheduled: datetime) -> bool:
    eastern = scheduled.astimezone(EASTERN)
    return 5 <= eastern.hour < 21


def build_rows(api_key: str, scheduled: datetime) -> list[dict[str, object]]:
    observed_utc = datetime.now(timezone.utc).replace(microsecond=0)
    observed_eastern = observed_utc.astimezone(EASTERN)
    rows = []
    for direction, result in collect_direction_results(api_key):
        print(display_result(direction, result), flush=True)
        rows.append(
            {
                "scheduled_timestamp_utc": scheduled.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "timestamp_utc": observed_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "timestamp_eastern": observed_eastern.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "date_est": observed_eastern.strftime("%Y-%m-%d"),
                "time_est": observed_eastern.strftime("%I:%M %p"),
                "day_of_week": observed_eastern.strftime("%A"),
                "direction": direction,
                **result,
            }
        )
    return rows


def normalize_existing_row(row: dict[str, str]) -> dict[str, str]:
    normalized = dict(row)
    if not normalized.get("scheduled_timestamp_utc"):
        normalized["scheduled_timestamp_utc"] = normalized.get("timestamp_utc", "")
    return {column: normalized.get(column, "") for column in CSV_COLUMNS}


def serialize_csv(rows: list[dict[str, object]]) -> str:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=CSV_COLUMNS)
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def append_unique_rows(bucket_name: str, new_rows: list[dict[str, object]]) -> bool:
    """Atomically append one scheduled sample pair to the canonical CSV."""
    client = storage.Client()
    blob = client.bucket(bucket_name).blob(CSV_OBJECT)
    scheduled_key = str(new_rows[0]["scheduled_timestamp_utc"])

    for _ in range(5):
        try:
            current = blob.download_as_text()
            generation = blob.generation
            existing = [normalize_existing_row(row) for row in csv.DictReader(io.StringIO(current))]
            create_precondition = generation
        except NotFound:
            existing = []
            create_precondition = 0

        if any(row["scheduled_timestamp_utc"] == scheduled_key for row in existing):
            return False

        combined = existing + new_rows
        try:
            blob.upload_from_string(
                serialize_csv(combined),
                content_type="text/csv; charset=utf-8",
                if_generation_match=create_precondition,
            )
            return True
        except PreconditionFailed:
            continue

    raise RuntimeError("CSV changed repeatedly while appending; try again")


@app.get("/")
def health():
    return jsonify(service="cape-traffic", status="ok")


@app.post("/")
def collect():
    try:
        scheduled = scheduled_time_from_request()
    except ValueError as error:
        return jsonify(error=str(error)), 400

    if not in_collection_window(scheduled):
        return jsonify(status="skipped", reason="outside 05:00-21:00 America/New_York")

    api_key = os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()
    bucket_name = os.environ.get("DATA_BUCKET")
    if not api_key or not bucket_name:
        return jsonify(error="service configuration is incomplete"), 500

    rows = build_rows(api_key, scheduled)
    created = append_unique_rows(bucket_name, rows)
    return jsonify(
        status="created" if created else "duplicate_skipped",
        scheduled_timestamp_utc=scheduled.strftime("%Y-%m-%dT%H:%M:%SZ"),
        rows_added=2 if created else 0,
    )
