# Local MCP read tools

This loopback adapter is for fixture-backed testing. [Phase 0 design and approval proposal](../../delivery/architecture/mcp_phase_0.md) covers the remote requirements and open identity decisions. The local service has four reads and uses the same existing activity tables and history entitlement as the web channel. There is no schema migration.

| Tool | Arguments and result |
|---|---|
| `get_athlete_profile` | No arguments. Returns current FTP in watts, max and resting HR in bpm, membership and a null effective date. |
| `search_activities` | `date_from` and `date_to` are ISO date or offset timestamp boundaries. Optional exact `activity_type` and `workout_type`. Optional inclusive minimums for elapsed seconds, rep count, mean rep duration in seconds and mean measured watts. Returns newest first with ties by descending activity ID. Carry forward `next_cursor` using the same filters and window. |
| `get_activity` | String `activity_id` from search and optional boolean `detail`. Detail includes up to 24 reps and 24 recoveries, with a truncation flag. Raw streams, model-generated feedback, and provider credentials are excluded. |
| `get_training_summary` | Same date boundaries as search. Returns entitled activity and classification counts, elapsed and moving seconds, verified power TSS and sensor coverage, plus a per-metric activity count. |

Example search arguments for an indoor threshold comparison are `{"date_from":"2025-12-12","date_to":"2026-12-12","activity_type":"VirtualRide","workout_type":"threshold","min_interval_count":3,"limit":10}`. The same filters work with six-, twelve- and twenty-four-month windows. Dates are UTC midnights and the upper bound is exclusive. Basic history intersects the window with the rolling twelve-month entitlement. Premium reads all eligible stored history within the requested window.

- Search examines up to 100 eligible candidate rows per call. Evidence filters apply after indexed owner/date lookup because the existing evidence is stored as JSON text. Sparse or empty pages may have a continuation. Cursors expire after one hour and bind the account, window and filters.
- The maximum date range is 732 days, page size is 25, and aggregate input is limited to 2,000 rides. A dense aggregate window returns `summary_window_too_dense`. Narrow the date range and combine sums and counts. If production workloads require indexed evidence filters, measure query plans first and propose a narrow stored classification and interval-summary projection.
- Available classification requires the stored power-provenance marker. Available execution requires the stored elapsed-coverage marker. Legacy, oversized or malformed evidence is treated as stale and omitted. Current storage has no revision timestamp tying both records to one version of the underlying data. The status describes recognized stored evidence, and no provider is called to resolve freshness.
- Unknown classifications are counted explicitly. Power calculations require measured provenance. Estimates appear only in `estimated_average_power_w`. IF and power TSS use the activity's stored FTP and power TSS uses moving time. A legacy generic TSS value has no reliable method marker and is excluded. Coverage totals sum observed seconds. To compute a coverage percentage, divide `paired_covered_s` by `coverage_elapsed_s` for the same sensor. Zero elapsed denominator means the percentage is unknown.
- The local adapter bounds request size, tool output, database connection and statement time, concurrent calls and calls per minute. HTTP 401 means obtain a new local token, 403 means insufficient scope or a disallowed origin, 405 means POST is required, and 429 carries Retry-After. Missing and out-of-entitlement ride IDs produce the same tool error. SQL failures produce `training_store_unavailable`. Retry transient store failure with backoff. Logs omit arguments, tokens and result contents.

## Local verification

Run the isolated tests from the repository root. The virtual environment installs no Flask or provider clients.

```bash
python3 -m venv /tmp/veloclicks-mcp-venv
/tmp/veloclicks-mcp-venv/bin/pip install -r flask/mcp_local/requirements.txt pytest
PYTHONPATH=flask:flask/app /tmp/veloclicks-mcp-venv/bin/python -m pytest flask/mcp_local/tests -q
```

For optional integration with the Compose fixture database, export a random local signing key of at least 32 bytes. Set `LOCAL_MCP_FIXTURE_USER_ID` to an account in that local database. Start the opt-in service, then use the following connection parameters in the test client. Legacy MCP clients negotiate via `initialize` followed by `notifications/initialized`.

```bash
export LOCAL_MCP_TEST_KEY="$(openssl rand -hex 32)"
docker compose --profile mcp-test up --build mcp-local
```

In another shell with the same test key and the fixture account ID set, mint a fifteen-minute bearer into a shell variable:

```bash
mcp_test_token=$(PYTHONPATH=flask:flask/app /tmp/veloclicks-mcp-venv/bin/python -c '
import os
from mcp_local.auth import issue_test_token
print(issue_test_token(os.environ["LOCAL_MCP_TEST_KEY"], int(os.environ["LOCAL_MCP_FIXTURE_USER_ID"])))
')
curl -sS http://127.0.0.1:8765/mcp \
  -H "Authorization: Bearer $mcp_test_token" \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -H 'MCP-Protocol-Version: 2025-11-25' \
  --data '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
unset mcp_test_token
```

Stop just this adapter with `docker compose --profile mcp-test stop mcp-local`. The remote implementation is documented in the [OAuth and MCP review guide](mcp-oauth-review.md). Hosted deployment and test workspace linking require deployment review. Sync remains outside the read-only release. The local token and rate limiter are isolated test facilities. They grant no access to production.
