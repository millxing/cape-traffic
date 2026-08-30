# Cape Traffic

Private Google Maps drive-time history between Brookline, MA and Chatham, MA, in both directions.

## Live setup

Google Cloud is the primary collector. Cloud Scheduler calls a private Cloud Run service every 15 minutes for departure slots from 5:00 AM through 8:45 PM Eastern (64 runs per day). Each run makes two `TRAFFIC_AWARE` Google Routes API calls and appends two rows to a private CSV in Cloud Storage.

The Maps key is restricted to the Routes API and stored in Secret Manager. The collector is not publicly callable; only its Scheduler identity has permission to invoke it. The data bucket uses uniform, non-public access. Exact resource identifiers are intentionally omitted because this repository is public.

The old GitHub Actions workflow is retained for manual emergency use only. It is no longer scheduled because GitHub's scheduled runs were too irregular for this dataset.

## Reliability and duplicate protection

- Cloud Scheduler supplies the intended run time, independent of when the request finishes.
- `scheduled_timestamp_utc` identifies a quarter-hour slot.
- A repeated delivery for the same slot does not append another pair of rows.
- Cloud Storage generation checks make each append atomic.
- Transient Routes API errors are retried up to three times.
- In a 31-day month this schedule makes at most 3,968 Routes API calls.

## Data columns

| Column | Meaning |
|---|---|
| `scheduled_timestamp_utc` | Unique scheduled quarter-hour, UTC |
| `timestamp_utc` | Actual observation time, UTC |
| `timestamp_eastern` | Actual observation time, America/New_York |
| `date_est` | Eastern date (`YYYY-MM-DD`) |
| `time_est` | Eastern time with AM/PM |
| `day_of_week` | Day name in Eastern time |
| `direction` | `brookline_to_chatham` or `chatham_to_brookline` |
| `duration_traffic_sec` | Drive time with live traffic, seconds |
| `duration_static_sec` | Drive time without traffic, seconds |
| `distance_meters` | Route distance |
| `route` | Route summary |

Older imported rows use their original `timestamp_utc` as `scheduled_timestamp_utc` the first time the Cloud Run collector rewrites the CSV.

## Code layout

- `traffic.py` contains the shared Google Routes client.
- `cloudrun/app.py` is the authenticated Cloud Run endpoint and atomic CSV writer.
- `collect.py` is the legacy local/GitHub collector.
- `tests/test_cloudrun.py` covers time-window, timestamp, migration, and request behavior.

## Local checks

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m unittest discover -s tests -v
```

The legacy local collector can still be run with:

```sh
GOOGLE_MAPS_API_KEY=your-key python3 collect.py
```
