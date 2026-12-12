# MCP historical stream retrieval

Add read-only `get_activity_streams(activity_id, start_s, end_s, streams, aggregation_s)` through the existing Veloclicks streams API. The Veloclicks API calls Strava. Use elapsed, half-open windows, default 30-second aggregation, and support 1/5/30/60 seconds. Allow time, watts, heartrate and cadence. Bound samples and response bytes, return units, coverage and explicit truncation, and preserve measured, estimated and missing power provenance. Aggregate observations without interpolation and reuse stream alignment.

Approved delegation uses an IAM-authenticated API Gateway route restricted to the MCP Lambda role. The Lambda signs the request with SigV4 and submits a digest reference to the existing OAuth grant, never an account ID or the OAuth bearer. Flask checks the trusted Gateway identity, revalidates issuer, resource, client, scope, expiry and revocation via the active access view, and applies existing ownership and entitlement. No broader MCP database grants, persistent stream cache or Strava credentials in MCP. Bound upstream calls and report throttling safely.

Test ownership, grant validation, missing samples, boundaries, aggregation, response limits, upstream failures and the existing REST contract. No deployment.
