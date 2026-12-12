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
| Extend the existing Veloclicks authentication service to provide standards-based OAuth authorisation for remote MCP, retaining existing accounts, credentials and PostgreSQL as the identity source. | Avoid duplicate identities, user re-registration and unnecessary paid identity-provider services. |
| Prefer a mature open-source OAuth implementation (Authlib is the preferred candidate); do not implement OAuth security protocols from scratch. Extend the Auth Lambda where practical and reuse SSM Parameter Store for secrets. | Minimise additional infrastructure and licence costs while preserving existing web authentication. |
| Validate the complete OAuth flow against current MCP and ChatGPT client requirements and obtain approval of the detailed design before remote integration. Introduce a paid provider only if a compelling technical or security need is demonstrated and approved. | Veloclicks retains responsibility for authorisation service security and operations. Authlib compatibility and incremental AWS costs remain to be validated. |

## Deployment

| Decision | Rationale |
| --- | --- |
| Keep Docker Compose as the primary local development workflow. | Run and test the application without requiring AWS deployment. |

Implementation details such as the Flask WSGI adapter, which modules share a deployment, and database hosting are proposals in [README.md](README.md), not decisions recorded here.
