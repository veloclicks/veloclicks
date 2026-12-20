# Veloclicks — C4 Architecture

Target architecture. The approved MCP and OAuth additions await deployment review. Existing components are based on repository evidence, not a live AWS audit. See [application architecture](application_architecture.md) for deployment and technology details.

## C1 — System Context

```mermaid
flowchart LR
 U["Athlete [Person]"]
 V["Veloclicks [Software system]<br/>Training data and analytics"]
 A["ChatGPT / AI agent [External system]"]
 S["Strava [External system]"]
 L["Anthropic [External system]"]
 U -->|Uses web application| V
 U -->|Requests training assistance| A
 A -->|Reads training data via MCP| V
 V -->|OAuth and activity retrieval| S
 V -->|Requests coaching| L
```

## C2 — Container
```mermaid
flowchart TB
  U["Athlete [Person]"]
  A["ChatGPT / AI agent [External system]"]
  S["Strava [External system]"]
  L["Anthropic [External system]"]
  subgraph V["Veloclicks [Software system]"]
    W["Web application [Container: Next.js]<br/>Training and activity UI"]
    F["Backend API and sync worker [Container: Flask / Python]<br/>Profile, analytics, Strava sync"]
    H["Auth API [Container: Python / Authlib]<br/>Web authentication and OAuth issuer"]
    T["Activities API [Container: Python]<br/>Activity lists and snapshots"]
    C["AI Coach [Container: Python]<br/>Generate coaching"]
    M["MCP server [Container: Python]<br/>Read-only resource server"]
    D[("Training database [Container: PostgreSQL]")]
    B[("Activity snapshots [Container: S3]")]
  end
  U -->|Uses HTTPS| W
  U -->|Uses| A
  W -->|REST HTTPS| F
  W -->|REST HTTPS| H
  W -->|REST HTTPS| T
  A -->|mcp.veloclicks.com| M
  A -->|OAuth code and S256 PKCE| H
  U -->|Sign-in and consent at oauth.veloclicks.com| H
  F -->|Invokes| C
  F -->|SQL| D
  H -->|SQL| D
  T -->|SQL| D
  M -->|SQL| D
  F -->|Publishes| B
  T -->|Reads| B
  F -->|OAuth and activity API| S
  C -->|Coaching requests HTTPS| L
  classDef proposed stroke-dasharray:5 3
  class M proposed
```

## C3 — Component

Each diagram zooms into one C2 container. Components are logical responsibilities, not independently deployed processes.

### Web application

```mermaid
flowchart TB
 U["Athlete [Person]"]
 subgraph W["Web application [Container: Next.js]"]
 UI["Training and activity views [Component]"]
 AUTH["Authentication interaction [Component]"]
 LOAD["Progressive activity loading [Component]"]
 UI --> AUTH
 UI --> LOAD
 end
 U --> UI
 AUTH --> H["Auth API [Container]"]
 LOAD --> T["Activities API [Container]"]
 UI --> F["Backend API [Container]"]
```

### Backend API and sync worker

```mermaid
flowchart TB
 subgraph F["Backend API and sync worker [Container: Flask]"]
 R["REST blueprints [Component]"]
 P["Profile service [Component]"]
 A["Activity service [Component]"]
 N["Analytics engine [Component]"]
 Q["Sync queue and coverage [Component]"]
 W["Scheduled worker [Component]"]
 S["Snapshot publisher [Component]"]
 G["Coaching gateway [Component]"]
 DB["Persistence [Component: Flask-SQLAlchemy]"]
 R --> P & A & N & Q & G
 W --> Q & S
 P & A & N & Q & S --> DB
 end
 DB --> D[("Training database [Container]")]
 Q --> X["Strava [External system]"]
 S --> B[("Activity snapshots [Container]")]
 G --> C["AI Coach [Container]"]
```

### Auth API

```mermaid
flowchart TB
 subgraph H["Auth API [Container]"]
 R["Web HTTP handler [Component]"]
 O["OAuth browser and token routes [Component: Flask / Authlib]"]
 S["Shared authentication service [Component]"]
 P["Auth repository [Component: psycopg2]"]
 G["Transactional OAuth store [Component: psycopg2]"]
 R --> S --> P
 O --> S
 O --> G
 end
 P --> D[("Training database [Container]")]
 G --> D
```

### Activities API

```mermaid
flowchart TB
 subgraph T["Activities API [Container]"]
 H["HTTP handler [Component]"]
 V["JWT verification [Component]"]
 P["Activity listing and pagination [Component: SQLAlchemy Core]"]
 E["Entitlement rules [Component]"]
 S["Snapshot reader [Component]"]
 H --> V
 H --> P & S
 P & S --> E
 end
 P --> D[("Training database [Container]")]
 S --> B[("Activity snapshots [Container]")]
```

### AI Coach

```mermaid
flowchart TB
 subgraph C["AI Coach [Container]"]
 H["Lambda handler [Component]"]
 S["Shared coaching service [Component]"]
 P["Coaching prompts [Component]"]
 H --> S --> P
 end
 S -->|Anthropic SDK| A["Anthropic [External system]"]
```

### Read-only MCP server

```mermaid
flowchart TB
 A["ChatGPT / AI agent [External system]"]
 subgraph M["MCP server [Container]"]
 H["MCP transport and tool dispatcher [Component]"]
 V["Delegated identity and policy [Component]"]
 T["Tool contracts [Component]"]
 P["Athlete profile and activity queries [Component]"]
 N["Analytics retrieval and aggregates [Component]"]

 R["Shared persistence [Component: SQLAlchemy]"]
 H --> V --> T
 T --> P & N
 P & N --> R
 end
 A -->|MCP HTTPS| H
 R --> D[("Training database [Container]")]
```

MCP uses shared stored-data queries and validates OAuth access against a restricted PostgreSQL projection. Authlib runs in the existing Auth Lambda behind a separate issuer hostname. Sync remains with the existing worker and is outside this MCP release.

## C4 — Code

Not in scope.
