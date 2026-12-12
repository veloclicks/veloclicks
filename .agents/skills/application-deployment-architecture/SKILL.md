---
name: application-deployment-architecture
description: Create or revise layered application deployment architecture diagrams showing channels, interfaces, deployment units, domain services, technologies, data and external integrations.
---
# Application deployment architecture
Use a layered logical/deployment hybrid, not a strict C4 view. Read current architecture, deployment templates and relevant implementation before drawing. Mark proposed and unverified elements explicitly. Separate production and local development diagrams.
- Top to bottom: channels; presentation/interfaces; deployment; data; external services.
- Draw explicit hosting boundaries around actual hosted components; use stepped boundaries to keep externally hosted data aligned with internal stores without implying co-location.
- Group Lambda functions by deployment mechanism (Zappa pale orange, SAM pale blue); Zappa and SAM are not runtime services. Scheduled invocation is not another Lambda unless separately deployed.
- Show green rectangular domain service labels inside each execution unit. Repeated labels indicate shared implementation where verified, not a remote service.
- Below services, use grey rounded pills for architecturally significant runtime frameworks, SDKs and data access technologies, not exhaustive dependencies.
- Security/configuration (IAM, SSM, runtime configuration) sits to the right inside hosting boundary where applicable.
- Use solid directed arrows for runtime dependencies; dashed outlines for proposed components. Route arrows to actual endpoints; avoid crossings where practical. Label non-obvious relationships. Size components to contents and importance; do not make small stores disproportionately wide.
- Keep Strava and Anthropic below data. Distinguish S3 snapshots from primary PostgreSQL.
- Use SVG with readable text, consistent spacing, restrained colors, legend, and explicit title/environment. Provide a rendered preview before finalizing revisions. Verify no clipping, overlaps, incorrect boundaries or misleading arrows. Do not expose secrets.
- Reference: delivery/architecture/application_deployment_architecture.svg. It is a target design, not live infrastructure inventory. Confirm exact service allocation and hosting before claiming deployment verification.
