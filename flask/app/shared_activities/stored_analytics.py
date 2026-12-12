"""Project versioned stored activity evidence into safe deterministic read models."""

import json
from math import isfinite

from .training_load import power_tss

WORKOUT_TYPES = frozenset({"endurance", "tempo", "threshold", "vo2"})
DETAIL_LIMIT = 24


def _object(value):
    """Accept dictionaries only and treat missing or invalid stored JSON as empty."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):
            return {}
    return value if isinstance(value, dict) else {}


def _list(value):
    """Treat malformed arrays in older stored analytics as missing."""
    return value if isinstance(value, list) else []


def _number(value):
    """Normalize numeric database values for JSON and preserve recorded zero."""
    if value is None or isinstance(value, (bool, str, dict, list)):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if isfinite(number) else None


def _metrics(source, fields):
    """Select only allowlisted numeric evidence from a parsed document."""
    return {key: value for key in fields.split() if (value := _number(source.get(key))) is not None}


def activity_view(row, *, detail=False):
    """Return compact evidence with explicit classification, provenance and cache state."""
    identity = _object(row["classification_data"])
    execution = _object(_object(row["execution_data"]).get("data"))
    classification = _object(identity.get("classification"))
    evidence = _object(identity.get("evidence_detail"))
    coverage = _object(execution.get("coverage"))
    source = identity.get("power_source")
    if source not in ("measured", "estimated", "unavailable"):
        source = "unknown"
    state = "available" if identity and source != "unknown" else "stale" if row["has_analytics"] else "missing"
    if state != "available":
        classification, evidence, coverage = {}, {}, {}
    workout = classification.get("workout_type")
    if not isinstance(workout, str) or workout not in WORKOUT_TYPES or classification.get("classification_method") == "unknown":
        workout = "unknown"

    summary = _object(evidence.get("summary"))
    observed = _object(execution.get("execution_summary")) if coverage else {}
    measured = source == "measured"
    np_w = _number(row["weighted_average_watts"]) if measured else None
    ftp_w = _number(row["ftp"])
    recoveries = _list(observed.get("recoveries"))
    drops = [drop for rest in recoveries if isinstance(rest, dict)
             and (drop := _number(rest.get("hr_drop_bpm"))) is not None]
    result = {
        "activity_id": str(row["id"]),
        "name": row["name"],
        "date_utc": row["start_date"].isoformat() + "Z",
        "activity_type": row["type"],
        "workout_type": workout,
        "analytics_status": state,
        "execution_status": "available" if coverage else "stale" if row["has_execution"] else "missing",
        "elapsed_s": _number(row["elapsed_time"]),
        "moving_s": _number(row["moving_time"]),
        "average_hr_bpm": _number(row["average_heartrate"]),
        "average_cadence_rpm": _number(row["average_cadence"]),
        "power_source": source,
        "average_power_w": _number(row["average_watts"]) if measured else None,
        "estimated_average_power_w": _number(row["average_watts"]) if source == "estimated" else None,
        "normalized_power_w": np_w,
        "activity_ftp_w": ftp_w,
        "intensity_factor": round(np_w / ftp_w, 3) if np_w is not None and ftp_w and ftp_w > 0 else None,
        "power_tss": power_tss(np_w, ftp_w, _number(row["moving_time"])),
        "hr_covered_s": _number(_object(coverage.get("hr")).get("covered_s")),
        "power_covered_s": _number(_object(coverage.get("power")).get("covered_s")) if measured else None,
        "interval_summary": {
            **_metrics(summary, "interval_count avg_interval_duration_s cadence_decay_rpm"),
            **(_metrics(summary, "avg_interval_power_w power_decay_w") if measured else {}),
            "recovery_count": len(recoveries) if "recoveries" in observed else None,
            "recoveries_with_hr": len(drops) if "recoveries" in observed else None,
        } if summary else None,
    }
    if detail:
        reps = [
            _metrics(rep, "rep_number duration_s avg_hr_bpm hr_at_end_bpm avg_cadence_rpm"
                     + (" avg_power_w" if measured else ""))
            for group in _list(evidence.get("sets")) if isinstance(group, dict)
            for rep in _list(group.get("intervals")) if isinstance(rep, dict)
        ]
        result["detail"] = {
            "intervals": reps[:DETAIL_LIMIT],
            "recoveries": [
                _metrics(rest, "after_rep duration_s work_end_hr_bpm recovery_end_hr_bpm hr_drop_bpm"
                         + (" avg_power_w" if measured else ""))
                for rest in recoveries[:DETAIL_LIMIT] if isinstance(rest, dict)
            ],
            "recovery_hr_window_s": _number(observed.get("recovery_hr_window_s")),
            "truncated": max(len(reps), len(recoveries)) > DETAIL_LIMIT,
        }
    return result
