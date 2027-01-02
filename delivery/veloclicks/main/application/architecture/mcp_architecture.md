# MCP and multi-channel architecture

Target production architecture, 2026-12-12. See the [application-wide architecture](application_architecture.md) for the browser, standalone Activities API and Coach. The delegated routes are implemented locally and await hosted verification.

![Veloclicks MCP delegation target production architecture](mcp_delegation.svg)

## Deployment boundaries

- The standalone MCP Lambda accepts Streamable HTTP from ChatGPT. The existing Auth Lambda issues OAuth tokens through Authlib and retains the web authentication endpoints.
- The MCP Lambda uses the existing limited PostgreSQL projections for stored training reads. It uses the IAM-authenticated Veloclicks API for historical streams, sync and sync status. Flask revalidates the live grant and resolves the account before accessing its data.
- Flask owns Strava credentials, activity entitlement and the queue. The existing scheduled worker imports missing activities and publishes snapshots. Existing activities and analytics stay intact.
- The existing `activities:read` grant is sufficient for all these tools. A user must explicitly ask for synchronisation. The existing per-account serialization, rate limits and queue semantics apply.

## MCP tools

| Tool | Capability |
|---|---|
| `get_athlete_profile` | Read athlete context |
| `search_activities` | Bounded, paginated historical search |
| `get_activity` | Retrieve detailed analytics on demand |
| `get_training_summary` | Deterministic period aggregates |
| `get_activity_streams` | Compare bounded elapsed-time windows of historical workouts |
| `sync_activities` | Queue the existing missing-only manual sync |
| `get_sync_status` | Read account sync state and revision |

The [local MCP adapter](../../../../../docs/engineering/mcp-local.md) provides the four fixture-backed stored-data tools. The [OAuth and MCP review guide](../../../../../docs/engineering/mcp-oauth-review.md) covers the delegated routes and hosted verification. [Phase 0](../../../projects/mcp/mcp_phase_0.md) records the original read-only transport design.
