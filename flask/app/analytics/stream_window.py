"""Build bounded elapsed-time comparisons from aligned Strava observations."""

from math import ceil, isfinite

from app.shared_activities.delegation import (
    AGGREGATION_SECONDS, DEFAULT_STREAMS, MAX_STREAM_END, MAX_STREAM_POINTS, STREAM_NAMES,
)
from .activity_samples import aligned_samples, elapsed_samples

UNITS = {
    "time": "s", "watts": "W", "heartrate": "bpm", "cadence": "rpm",
    "grade_smooth": "%", "altitude": "m", "distance": "m",
}


def parse_window(args):
    """Validate explicit elapsed boundaries and a small allowlist before fetching data."""
    allowed = {"start_s", "end_s", "types", "aggregation_s"}
    if set(args) - allowed or any(len(values) != 1 for _, values in args.lists()):
        raise ValueError("invalid_stream_window")
    try:
        start = int(args["start_s"])
        end = int(args["end_s"])
        aggregation = int(args.get("aggregation_s", "30"))
    except (ValueError, KeyError) as error:
        raise ValueError("invalid_stream_window") from error
    names = args.get("types", ",".join(DEFAULT_STREAMS)).split(",")
    if not 0 <= start < end <= MAX_STREAM_END or aggregation not in AGGREGATION_SECONDS:
        raise ValueError("invalid_stream_window")
    if len(names) != len(set(names)) or any(name not in STREAM_NAMES for name in names):
        raise ValueError("invalid_stream_types")
    return start, end, aggregation, [name for name in names if name != "time"]


def summarize_streams(streams, *, start, end, aggregation, names, power_source):
    """Summarize aligned observations per bucket and report elapsed coverage separately."""
    effective_end = min(end, start + aggregation * MAX_STREAM_POINTS)
    samples = aligned_samples(streams, {name: name for name in names},
                              measured=power_source in ("measured", "estimated"))
    if len(samples.index) == 0:
        raise ValueError("streams_unavailable")
    selected = samples.loc[(samples.index >= start) & (samples.index < effective_end)]
    # Restrict the expansion to this window plus the preceding recorder sample.
    # Preserve the recorder's normal cadence when trimming a short window.
    covered = elapsed_samples(samples, end=effective_end, start=start)
    reducers = {name: "last" if name == "distance" else "mean" for name in names}
    buckets = selected.groupby((selected.index - start) // aggregation)
    values = buckets.agg(reducers) if reducers else selected
    points = []
    coverage = {}
    for name in names:
        coverage[name] = {"observed_samples": int(selected[name].count()),
                          "covered_s": int(covered[name].count())}
    for bucket in range(ceil((effective_end - start) / aggregation)):
        point = {"time": start + bucket * aggregation}
        for name in names:
            value = values.at[bucket, name] if bucket in values.index else float("nan")
            point[name] = round(float(value), 2) if isfinite(value) else None
        points.append(point)
    return {"start_s": start, "end_s": effective_end, "requested_end_s": end,
            "aggregation_s": aggregation, "truncated": effective_end < end,
            "next_start_s": effective_end if effective_end < end else None,
            "power_source": power_source if "watts" in names else None,
            "units": {name: UNITS[name] for name in ("time", *names)},
            "coverage": coverage, "points": points}
