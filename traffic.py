"""Shared Google Routes API client for Cape Traffic collectors."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

API_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
FIELD_MASK = "routes.duration,routes.staticDuration,routes.distanceMeters,routes.description"

BROOKLINE = "Brookline, MA"
CHATHAM = "Chatham, MA"

DIRECTIONS = [
    ("brookline_to_chatham", BROOKLINE, CHATHAM),
    ("chatham_to_brookline", CHATHAM, BROOKLINE),
]


def parse_duration(value: str) -> int:
    """Convert a Routes API duration such as ``5432s`` to whole seconds."""
    return int(round(float(value.rstrip("s"))))


def get_route(
    api_key: str,
    origin: str,
    destination: str,
    *,
    attempts: int = 3,
) -> dict[str, int | str]:
    """Fetch one traffic-aware route, retrying transient API failures."""
    body = {
        "origin": {"address": origin},
        "destination": {"address": destination},
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_AWARE",
    }
    request = urllib.request.Request(
        API_URL,
        data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json",
            "X-Goog-Api-Key": api_key,
            "X-Goog-FieldMask": FIELD_MASK,
        },
    )

    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                data = json.loads(response.read())
            route = data["routes"][0]
            return {
                "duration_traffic_sec": parse_duration(route["duration"]),
                "duration_static_sec": parse_duration(route["staticDuration"]),
                "distance_meters": route["distanceMeters"],
                "route": route.get("description", ""),
            }
        except urllib.error.HTTPError as error:
            retryable = error.code == 429 or 500 <= error.code < 600
            if not retryable or attempt == attempts:
                raise
        except (TimeoutError, urllib.error.URLError):
            if attempt == attempts:
                raise

        time.sleep(2 ** (attempt - 1))

    raise RuntimeError("Routes API retry loop ended unexpectedly")


def collect_direction_results(api_key: str) -> list[tuple[str, dict[str, int | str]]]:
    """Collect both directions before the caller persists either one."""
    results = []
    for direction, origin, destination in DIRECTIONS:
        results.append((direction, get_route(api_key, origin, destination)))
    return results


def display_result(direction: str, result: dict[str, int | str]) -> str:
    """Format a concise log line for one collected direction."""
    minutes = int(result["duration_traffic_sec"]) / 60
    return f"{direction}: {minutes:.1f} min ({result['route']})"
