# Veloclicks — C4 Level 2: Container diagram (target)
A logical container view, not a deployment diagram. Each independently executable application or data store is a container. The sync worker is part of the Flask application in AWS. MCP is proposed. The external AI agent is a software system acting on behalf of the athlete.
```mermaid
flowchart TB
  U["Athlete [Person]"]
  A["ChatGPT / AI agent [External system]"]
  S["Strava [External system]"]
  L["Anthropic [External system]"]
  subgraph V["Veloclicks [Software system]"]
    W["Web application [Container: Next.js]<br/>Training and activity UI"]
    F["Backend API and sync worker [Container: Flask / Python]<br/>Profile, analytics, Strava sync"]
    H["Auth API [Container: Python]<br/>Authentication"]
    T["Activities API [Container: Python]<br/>Activity lists and snapshots"]
    C["AI Coach [Container: Python]<br/>Generate coaching"]
    M["MCP server [Container: Python, proposed]<br/>Agent access to training data and sync"]
    D[("Training database [Container: PostgreSQL]")]
    B[("Activity snapshots [Container: S3]")]
  end
  U -->|Uses HTTPS| W
  U -->|Uses| A
  W -->|REST HTTPS| F
  W -->|REST HTTPS| H
  W -->|REST HTTPS| T
  A -->|MCP HTTPS| M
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
MCP enqueues sync work through the database; the existing worker processes it. The diagram omits API Gateway, IAM, SSM, EventBridge and physical hosting boundaries deliberately. Exact deployed topology and Neon hosting have not been independently verified. See the separate application deployment architecture SVG for the hybrid view.
