# Architecture Decision Log

> **These decisions were made with ChatGPT.** This document records the current agreed architectural direction, not an audit trail. Remove or rewrite decisions when they no longer apply. Git retains version history.

## Architecture

| Decision | Rationale |
| --- | --- |
| Organise modules by business responsibility, independently of deployment units. | Logical modules do not imply one Lambda per module. |
| Strava owns Strava OAuth and access/refresh tokens; Analytics owns deterministic classification, intervals, snapshots and power metrics (power curve, power zones, TSS). | Keep external integration, analysis and coaching responsibilities distinct. |

## Application design

| Decision | Rationale |
| --- | --- |
| Retain Flask for the existing HTTP API. | Avoid a rewrite without a demonstrated benefit. |
| Keep business logic independent of Lambda, SAM and other hosting-specific entry points. | Enable local testing and future hosting portability. |
| Refactor incrementally rather than reorganising the entire codebase. | Preserve existing behaviour and avoid unnecessary complexity. |

## Identity and MCP authorisation

| Decision | Rationale |
| --- | --- |
| Use Authlib within the existing Auth Lambda at `oauth.veloclicks.com`. Retain existing accounts, passwords and web authentication. | A first-party issuer can reuse PostgreSQL and scoped Parameter Store secrets without a separate identity provider. |
| Expose MCP at `mcp.veloclicks.com` through a dedicated SAM deployment. Use one predefined confidential ChatGPT client initially and require the `activities:read` scope. | The MCP resource server can authorize against live account ownership and history access. Tool discovery exposes descriptions only. |
| Delegate historical streams and sync through IAM-authenticated calls from MCP to the Veloclicks API. Use the existing OAuth grant, account ownership and entitlements. | The Veloclicks API owns provider credentials and reuses existing Strava services, rate limits and the durable queue. |
| An explicit user request authorizes a missing-only manual sync using the existing `activities:read` grant. | Existing accounts can request imports without a second scope or consent flow. The worker retains existing activities and analytics. |
| Require S256 PKCE, audience-bound opaque tokens and rotating refresh tokens with family revocation. | Authlib handles the grants. Transactional persistence enforces one-time exchanges and closes used token families on replay. |
| Require staging compatibility, regression results and deployment review before public activation. | Client callbacks, gateway behavior and production routing need environment-specific verification. |

The owner approved this design. See [Phase 0](../../analyse/mcp_phase_0.md) for compatibility and rollout gates.

## Deployment

| Decision | Rationale |
| --- | --- |
| Keep Docker Compose as the primary local development workflow. | Run and test the application without requiring AWS deployment. |

Implementation details such as the Flask WSGI adapter, which modules share a deployment, and database hosting are proposals in [README.md](README.md), not decisions recorded here.
