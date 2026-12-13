# Extend MCP activity streams with terrain and distance

## Objective
Enable historical climbing and outdoor ride comparisons using gradient, elevation and cumulative distance alongside existing power, cadence and heart rate streams.

## Requirements
- Extend existing `get_activity_streams` and its API retrieval path to support `grade_smooth` (percent), `altitude` (metres), and `distance` (cumulative metres).
- Inspect existing stream retrieval, allowlists and alignment logic first; reuse existing components. No new endpoint or tool unless absolutely necessary.
- Preserve time alignment, elapsed-window semantics, existing aggregation intervals and native-resolution retrieval. Do not interpolate or fabricate missing observations.
- For aggregated windows use mean of available observations for gradient and altitude, and last observed value for cumulative distance. Preserve negative gradients and original cumulative distance in partial windows; never rebase distance to zero. Empty windows remain missing.
- Preserve existing default behaviour, response limits, authentication, entitlement and ownership checks.
- Update tool descriptions and relevant documentation with units, aggregation semantics and an example requesting terrain streams alongside power and cadence.

## Acceptance criteria
- Tests cover all three streams, native and aggregated retrieval, time alignment, partial windows, missing/unequal-length streams, negative gradients, cumulative distance and response limits.
- Existing MCP and REST regression tests pass.
- Report changes, test results, deviations and any deployment or tool-schema refresh requirements.
- Commit implementation separately. Do not deploy.
