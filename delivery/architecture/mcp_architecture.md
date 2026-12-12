# MCP and multi-channel architecture

Target architecture, 2026-12-12. Extends [Application Architecture](application_architecture.md). MCP is proposed, not deployed. Existing channel topology is based on that document, not a live infrastructure audit.

```mermaid
flowchart TB
    Browser[Web browser] --> Web[Next.js / Vercel]
    Agent[ChatGPT / other MCP clients] --> MCPGateway[HTTPS / MCP API Gateway]
    Strava[Strava API] -->|OAuth callback| Flask
    Web -->|REST| FlaskGateway[Flask API Gateway]
    Web -->|REST| NativeGateway[Standalone REST API gateways]
    subgraph AWS[AWS eu-west-2]
        subgraph Zappa[Zappa-managed Lambda deployment]
            Flask[Flask API Lambda]
            Worker[Scheduled sync worker invocation]
        end
        subgraph SAM[SAM-managed standalone Lambdas]
            Auth[Auth Lambda]
            Activities[Activities Lambda]
            Coach[Coach Lambda]
            MCP[Proposed MCP Lambda]
        end
        Schedule[EventBridge] --> Worker
        FlaskGateway --> Flask
        NativeGateway --> Auth
        NativeGateway --> Activities
        MCPGateway --> MCP
        Flask -->|Existing coaching invocation| Coach
        Flask --> Domain
        Worker --> Domain
        Auth --> Domain
        Activities --> Domain
        MCP --> Domain
        Coach --> Coaching[Shared coaching service]
        Domain[Shared Python domain services: identity, profile, activities, analytics, sync]
        Domain --> ORM[SQLAlchemy / persistence]
        Secrets[SSM Parameter Store]
    end
    ORM --> DB[(PostgreSQL: activities, analytics, sync queue and status)]
    Domain -->|OAuth / activity retrieval| Strava
    Coaching --> Anthropic[Anthropic API]
    Activities --> Snapshots[Private activity snapshots]
    Domain --> Snapshots
    Local[Local Docker: Flask, worker and MCP adapters] -. same source code .-> Domain
    classDef proposed stroke-dasharray: 5 5;
    class MCP,MCPGateway proposed;
```

## Deployment boundaries

- Zappa deploys the Flask API onto AWS Lambda; it is not a separate compute platform. The scheduled worker currently uses a Zappa invocation.
- SAM deploys the standalone Auth, Activities and Coach Lambdas. The proposed MCP Lambda is another standalone deployment, exposed through API Gateway using stateless Streamable HTTP, subject to transport validation.
- Shared domain services are Python code packaged into each relevant deployment, not a separately hosted service. Arrows to shared code represent in-process calls, not network requests. The diagram expresses the target domain boundary; existing adapters may require refactoring to reach it.
- MCP reads stored activity and analytics data directly through shared services and persistence. It must not invoke Flask/Zappa to answer queries, nor invoke the existing AI Coach to interpret results.
- MCP sync requests enqueue durable work through the same domain service used by the web channel. The existing scheduled worker processes the queue asynchronously; MCP returns a job identifier and exposes status. This is an indirect dependency on the current worker deployment, not a synchronous Zappa invocation.
- Local Docker uses the same domain code without requiring AWS Lambda emulation. SSM supplies deployment configuration/secrets; secrets are never returned by MCP. Snapshot storage is shown logically rather than prescribing a new storage deployment.

## Proposed MCP tools

| Tool | Capability |
|---|---|
| `get_athlete_profile` | Read athlete context |
| `search_activities` | Bounded, paginated historical search |
| `get_activity` | Retrieve detailed analytics on demand |
| `get_training_summary` | Deterministic period aggregates |
| `sync_activities` | Request asynchronous sync |
| `get_sync_status` | Read job progress |

Read-only tools precede sync implementation. All tools enforce authenticated identity, ownership and existing entitlements. OAuth integration, scopes, throttling, per-user quotas, concurrency, idempotency, audit logging, bounded responses and semantic documentation must be specified before implementation. Do not expose Strava tokens or credentials in tool responses.

## Open validation items

- Inspect current domain imports and Flask application-context dependencies before choosing extraction/refactoring scope.
- Confirm deployed routing and worker topology against current infrastructure; the existing architecture document contains historical snapshots.
- Validate MCP transport and OAuth compatibility with target clients and API Gateway/Lambda.
- Confirm existing sync queue and snapshot publication interfaces can be reused without introducing a second sync implementation.
