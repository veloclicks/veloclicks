# Admin CLI Commands

Administrative CLI commands for batch processing and data operations.

## Prerequisites

The Flask app must be running in Docker:
```bash
docker compose up
```

## Available Commands

### User Information

Display user details by username (email):

```bash
docker compose exec flask flask admin user-info --username patrick@veloclicks.com
```

**Output includes:**
- User ID, email, name
- Membership type
- Personal info (sex, date of birth)
- Training metrics (FTP, max/resting heart rate)
- Strava connection status
- Activity count and most recent activity
- **Password is NOT displayed**

### List Activities

List all activities for a user in a specific month with key metrics:

```bash
# List activities for November 2024
docker compose exec flask flask admin list-activities --user-id 1 --year 2024 --month 11
```

**Output includes:**
- Activity ID, Date, Name
- Duration (HH:MM:SS)
- TSS (Training Stress Score)
- NP (Normalized Power / Weighted Average Watts)
- Whether power curve data exists
- Summary statistics

**Note:** Year must be 2018 or later.

### Calculate All Metrics

Calculate power metrics (power curve + distribution) and TSS for activities by month/year:

```bash
# For a specific month
docker compose exec flask flask admin calculate-metrics --user-id 1 --year 2024 --month 11

# For an entire year
docker compose exec flask flask admin calculate-metrics --user-id 1 --year 2024

# Skip activities that already have metrics
docker compose exec flask flask admin calculate-metrics --user-id 1 --year 2024 --skip-existing
```

### Calculate Power Metrics Only

Calculate only power curve and power distribution:

```bash
# For a specific month
docker compose exec flask flask admin calculate-power --user-id 1 --year 2024 --month 11

# For an entire year
docker compose exec flask flask admin calculate-power --user-id 1 --year 2024

# Skip activities that already have power metrics
docker compose exec flask flask admin calculate-power --user-id 1 --year 2024 --skip-existing
```

### Calculate TSS Only

Calculate only Training Stress Score (TSS):

```bash
# For a specific month
docker compose exec flask flask admin calculate-tss --user-id 1 --year 2024 --month 11

# For an entire year
docker compose exec flask flask admin calculate-tss --user-id 1 --year 2024

# Skip activities that already have TSS
docker compose exec flask flask admin calculate-tss --user-id 1 --year 2024 --skip-existing
```

## Command Options

### Common Options

- `--user-id` (required): User ID to process activities for
- `--year` (required): Year to process (e.g., 2024)
- `--month` (optional): Specific month to process (1-12). If omitted, processes entire year
- `--skip-existing` (flag): Skip activities that already have calculated metrics

## Output

Each command provides detailed progress output:

```
Starting metrics calculation for user 1, period: 2024-11
--------------------------------------------------------------------------------
Found 15 activities
--------------------------------------------------------------------------------

Activity 16600225412 (2024-11-15): Morning Ride
  [Power] ✓ Calculated
    - Power curve: 7200 data points
    - Time in zones: 7 zones
  [TSS] ✓ Calculated: 145.3

Activity 16589423801 (2024-11-14): Evening Ride
  [Power] No power data available
  [TSS] ✓ Calculated: 78.5

...

================================================================================
SUMMARY
================================================================================
Total activities processed: 15

Power Metrics:
  Success: 12
  Skipped: 2
  Failed:  1

TSS:
  Success: 14
  Skipped: 1
  Failed:  0
================================================================================
```

## Examples

### Backfill all metrics for 2024
```bash
docker compose exec flask flask admin calculate-metrics --user-id 1 --year 2024
```

### Process only November 2024, skip existing
```bash
docker compose exec flask flask admin calculate-metrics --user-id 1 --year 2024 --month 11 --skip-existing
```

### Calculate only power metrics for Q4 2024
```bash
for month in 10 11 12; do
  docker compose exec flask flask admin calculate-power --user-id 1 --year 2024 --month $month
done
```

### Calculate TSS for multiple users
```bash
for user_id in 1 2 3; do
  docker compose exec flask flask admin calculate-tss --user-id $user_id --year 2024
done
```

## Troubleshooting

### Container not running
```bash
docker compose up -d
```

### Check logs for errors
```bash
docker compose logs -f flask
```

### Database connection issues
Ensure the database is running and accessible:
```bash
docker compose ps
```

### No activities found
Verify the user has activities in the specified period:
```bash
docker compose exec flask flask shell
>>> from app.models.strava import Activity
>>> Activity.query.filter_by(user_id=1).count()
```

## Notes

- These commands query activities by `start_date_local` (local activity time)
- Activities are processed in chronological order (oldest first)
- Each calculation saves results to the database immediately
- Failed calculations are logged but don't stop processing of other activities
- Power metrics require power data from Strava streams
- TSS calculation requires heart rate data and user's max/resting heart rate settings


## Deterministic activity analysis (available now)

```bash
docker compose exec flask flask admin analyse-activity --user-id 1 --mode full 21237566019 21071238991
```
Replace the example account and activity IDs with your own. This persists classification and execution analytics, without calling the AI Coach. The separate calculate-metrics command handles power curves, zones and TSS.

## Recover missing Strava activities from 2026

Use a local or otherwise approved environment and start its existing durable worker. Docker Compose calls the app service `flask` and the worker service `activities-worker`.

```bash
docker compose up -d flask activities-worker
docker compose exec flask flask admin sync-activities --user-id 1 --from 2026-01-01 --to 2027-01-01 --dry-run
docker compose exec flask flask admin sync-activities --user-id 1 --from 2026-01-01 --to 2027-01-01
docker compose exec flask flask admin sync-activities --user-id 1 --status
```

The dates are UTC with an exclusive end. The maximum requested window is one calendar year. The command prints the effective dates after clipping to membership entitlement and the current time. Dry run only reads account and queue state. A connected Strava account is required to enqueue. If work is already active or waiting out a rate limit, check status and retry the requested window when the slot is free.

The worker rechecks the requested range even if coverage already exists. It inserts missing IDs without updating existing rides or analytics, and retains its normal page retry and snapshot behavior. The CLI returns after enqueueing. The fixture regression uses the dates and command forms above and covers duplicate IDs, boundaries and rate limits.

## Recalculate analytics for the last three months

This fixed example covers 12 September through 12 December 2026 inclusive. Replace the two dates to run a different three-month period. Omit `--activity-type VirtualRide` to select all activity types.

```bash
docker compose exec flask flask admin analyse-activity --user-id 1 --from 2026-09-12 --to 2026-12-13 --activity-type VirtualRide --limit 20 --dry-run
docker compose exec flask flask admin analyse-activity --user-id 1 --from 2026-09-12 --to 2026-12-13 --activity-type VirtualRide --limit 20
```

Range mode uses UTC half-open dates and defaults to `full` deterministic analysis. It selects newest first with activity ID as a tie-breaker, respects account ownership and entitlement, and limits each batch to 20 by default (maximum 100). Without `--skip-existing`, a batch recalculates its selected rides. To process more results, use narrower windows for a forced refresh or add `--skip-existing` to advance past rides that already have power provenance and elapsed coverage. Those markers establish completeness, with no guarantee of algorithm version freshness. Dry run prints the same selection without retrieving streams or writing.

A full refresh updates classification and execution together and clears the saved coaching payload and generated activity insight in the same commit. A failed refresh preserves the previous analytics and coaching. A successful batch does not call Coach or enqueue sync. The batch stops on Strava throttling, connection failure or unavailable streams, and prints the remaining count. Retry after the reported delay when present. The separate `calculate-metrics` command still computes stored power curves, zones and TSS.

The local CLI regression uses the example dates and filters against fixture rides and covers default recalculation, dry run, retry and cache invalidation. See [the analytics spec](../../../codex/20261212_cli_batch_analytics.md).
