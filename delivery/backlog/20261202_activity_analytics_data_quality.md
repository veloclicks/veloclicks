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

## Additional evidence — morning commute, 2026-12-02

User-provided analytics payload: activity duration 3605 s, moving time 3152 s, HR coverage 2169 s, HR zone durations 32 + 251 + 368 + 161 + 0 = 812 s. Average power 92 W with power_data_s=0 and null block power values. Block at t_s=3480 reports hr_data_s=2 but both average and maximum HR are null. Investigate whether coverage counts samples or elapsed time and whether null-valued samples contribute to coverage. Raw streams are needed to establish the root cause. The classification is endurance based on average HR 122 bpm, while reported zone distribution places 65.1% in Z3–Z4; verify zone weighting before interpreting this discrepancy.
