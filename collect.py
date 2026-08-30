#!/usr/bin/env python3
"""Collect Google Maps drive-time estimates between Brookline, MA and Chatham, MA.

Calls the Google Routes API (computeRoutes) once per direction with live
traffic and appends one CSV row per direction to data/travel_times.csv.

Requires env var GOOGLE_MAPS_API_KEY. Uses only the Python standard library.
"""

import csv
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from traffic import collect_direction_results, display_result

CSV_PATH = Path(__file__).parent / "data" / "travel_times.csv"
CSV_COLUMNS = [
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
def main():
    api_key = os.environ.get("GOOGLE_MAPS_API_KEY")
    if not api_key:
        sys.exit("GOOGLE_MAPS_API_KEY is not set")

    now_utc = datetime.now(timezone.utc)
    now_east = now_utc.astimezone(ZoneInfo("America/New_York"))

    rows = []
    for direction, result in collect_direction_results(api_key):
        rows.append({
            "timestamp_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "timestamp_eastern": now_east.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "date_est": now_east.strftime("%Y-%m-%d"),
            "time_est": now_east.strftime("%I:%M %p"),
            "day_of_week": now_east.strftime("%A"),
            "direction": direction,
            **result,
        })
        print(display_result(direction, result))

    CSV_PATH.parent.mkdir(exist_ok=True)
    is_new = not CSV_PATH.exists()
    with open(CSV_PATH, "a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        if is_new:
            writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
