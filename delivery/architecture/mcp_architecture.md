# MCP and multi-channel architecture

Target architecture, 2026-12-12. Extends [Application Architecture](application_architecture.md). The approved read-only MCP design awaits deployment review. Existing channel topology is based on that document, not a live infrastructure audit.

```mermaid
flowchart TB
    Browser[Web browser] --> Web[Next.js / Vercel]
    Agent[ChatGPT] --> MCPGateway[mcp.veloclicks.com / HTTP API]
    Agent --> OAuthGateway[oauth.veloclicks.com / OAuth REST API]
    Strava[Strava API] -->|OAuth callback| Flask
    Web -->|REST| FlaskGateway[Flask API Gateway]
    Web -->|REST| NativeGateway[Standalone REST API gateways]
    subgraph AWS[AWS eu-west-2]
        subgraph Zappa[Zappa-managed Lambda deployment]
            Flask[Flask API Lambda]
            Worker[Scheduled sync worker invocation]
        end
        subgraph SAM[SAM-managed standalone Lambdas]
            Auth[Auth Lambda: web auth and Authlib OAuth]
            Activities[Activities Lambda]
            Coach[Coach Lambda]
            MCP[MCP Lambda: read-only]
        end
        Schedule[EventBridge] --> Worker
        FlaskGateway --> Flask
        NativeGateway --> Auth
        OAuthGateway --> Auth
        NativeGateway --> Activities
        MCPGateway --> MCP
        Flask -->|Existing coaching invocation| Coach
        Flask --> Domain
        Worker --> Domain
        Auth -->|Account verification and OAuth grants| DB
        MCP -->|Scoped reads and token verification| DB
        Activities -->|Activity lists| DB
        Coach -->|Coaching| Anthropic[Anthropic API]
        Domain[Shared Python activity and sync services]
        Secrets[SSM Parameter Store]
        Auth -->|Scoped config| Secrets
        MCP -->|Scoped config| Secrets
    end
    ORM --> DB[(PostgreSQL: users, OAuth grants, activities, analytics and sync queue)]
    Domain -->|Strava authorization and activity retrieval| Strava
    Activities --> Snapshots[Private activity snapshots]
    Domain --> Snapshots
    classDef proposed stroke-dasharray: 5 5;
    class MCP,MCPGateway,OAuthGateway proposed;
```

## Deployment boundaries

- Zappa deploys the Flask API onto AWS Lambda; it is not a separate compute platform. The scheduled worker currently uses a Zappa invocation.
- SAM deploys the standalone Auth, Activities and Coach Lambdas. The MCP Lambda is a separate standalone deployment, exposed through API Gateway using stateless Streamable HTTP, subject to transport validation.
- Shared domain services are Python code packaged into each relevant deployment, not a separately hosted service. Arrows to shared code represent in-process calls, not network requests. The diagram expresses the target domain boundary; existing adapters may require refactoring to reach it.
- MCP reads stored activity and analytics data directly through shared services and persistence. It must not invoke Flask/Zappa to answer queries, nor invoke the existing AI Coach to interpret results.
- A later sync release can reuse the existing durable enqueue service and worker. The read-only release exposes no sync endpoints.
- Local Docker uses the same domain code without requiring AWS Lambda emulation. SSM supplies deployment configuration/secrets; secrets are never returned by MCP. Snapshot storage is shown logically rather than prescribing a new storage deployment.

## Approved read-only tools

| Tool | Capability |
|---|---|
| `get_athlete_profile` | Read athlete context |
| `search_activities` | Bounded, paginated historical search |
| `get_activity` | Retrieve detailed analytics on demand |
| `get_training_summary` | Deterministic period aggregates |

All four tools enforce authenticated identity, ownership and existing entitlements. The MCP resource server uses the `activities:read` scope, one concurrent read per account and a shared PostgreSQL request quota.

## Open validation items

- Confirm deployed routing and worker topology against current infrastructure; the existing architecture document contains historical snapshots.
- Validate MCP transport and OAuth compatibility with target clients and API Gateway/Lambda.
- Validate the sync queue and snapshot publication interfaces before introducing write tools.

## Validation and local implementation

[Phase 0 validation and approval proposal](mcp_phase_0.md) records the proposed identity and transport choices and the approved design and remaining deployment review. The [local MCP adapter](../../docs/engineering/mcp-local.md) provides four fixture-backed stored-data tools. The remote read-only implementation awaits staging verification and deployment review. Sync tools remain a later phase.
