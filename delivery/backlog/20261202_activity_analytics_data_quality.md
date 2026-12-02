# Activity analytics: HR coverage, zone durations and estimated power

- Type: Defect investigation
- Status: Open
- Reported: 2026-12-02

## Observations

Evening commute, 1 December 2026 (approximately 66 minutes), as reported in the analytics review:
- HR zone durations total 916 seconds versus 2,460 seconds reported HR coverage.
- Average power is reported as 67 W despite no recorded power stream.
- Reported HR coverage is approximately 62% of activity duration.

These are reported observations, not independently reproduced defects. Partial HR coverage may be legitimate; estimated power may be intentional. Confirm the source payload and metric semantics before changing code. Check whether the previously identified sample-count versus elapsed-time HR bug is related.

## Acceptance criteria

- Reproduce or explain each observation using the original activity streams and analytics payload.
- HR coverage and zone durations use elapsed time consistently; any unclassified or missing HR time is accounted for explicitly.
- Measured, estimated and unavailable power are distinguished; estimated power is not presented as measured or used silently for power-based coaching.
- Coaching qualifies conclusions when coverage is incomplete and does not mistake sample counts for elapsed seconds.
- Add regression tests covering irregular sampling, gaps, absent power streams and estimated power.
- Document metric semantics and any intentional differences between coverage and zone totals.

## Scope

Investigation and backlog only. No implementation or deployment authorised by this item.
