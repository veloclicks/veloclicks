"""
Metric derivation from raw Strava activity stream data.

Functions here take raw power/HR/cadence streams or already-extracted
interval/recovery lists and compute derived metrics. No classification
or detection logic lives here.
"""

import json

import pandas as pd

from app.analytics.activity_samples import elapsed_samples, rolling_power_30s


# ============================================================================ #
# JSON serialisation helper                                                      #
# ============================================================================ #

class _NumpyEncoder(json.JSONEncoder):
    def default(self, obj):
        if hasattr(obj, 'item'):
            return obj.item()
        if hasattr(obj, 'tolist'):
            return obj.tolist()
        return super().default(obj)


# ============================================================================ #
# Snapshot frequency                                                             #
# ============================================================================ #

SHORT_INTERVAL_THRESHOLD_S     = 300
LONG_INTERVAL_THRESHOLD_S      = 1200
VERY_LONG_INTERVAL_THRESHOLD_S = 3600
ENDURANCE_INTERVAL_THRESHOLD_S = 7200
ULTRA_INTERVAL_THRESHOLD_S     = 18000   # 5 hours

SHORT_SNAPSHOT_INTERVAL_S      = 15
MEDIUM_SNAPSHOT_INTERVAL_S     = 30
LONG_SNAPSHOT_INTERVAL_S       = 60
VERY_LONG_SNAPSHOT_INTERVAL_S  = 120
ENDURANCE_SNAPSHOT_INTERVAL_S  = 300     # 5 min — 2hr to 5hr rides
ULTRA_SNAPSHOT_INTERVAL_S      = 900     # 15 min — 5hr+ rides

MIN_SNAPSHOTS_FOR_THIRDS = 6


def snapshot_interval_s(duration_s: int) -> int:
    """Return the appropriate snapshot bucket size for a given interval duration."""
    if duration_s < SHORT_INTERVAL_THRESHOLD_S:
        return SHORT_SNAPSHOT_INTERVAL_S
    elif duration_s < LONG_INTERVAL_THRESHOLD_S:
        return MEDIUM_SNAPSHOT_INTERVAL_S
    elif duration_s < VERY_LONG_INTERVAL_THRESHOLD_S:
        return LONG_SNAPSHOT_INTERVAL_S
    elif duration_s < ENDURANCE_INTERVAL_THRESHOLD_S:
        return VERY_LONG_SNAPSHOT_INTERVAL_S
    elif duration_s < ULTRA_INTERVAL_THRESHOLD_S:
        return ENDURANCE_SNAPSHOT_INTERVAL_S
    else:
        return ULTRA_SNAPSHOT_INTERVAL_S


# ============================================================================ #
# Per-interval metric extraction                                                 #
# ============================================================================ #

def compute_interval_metrics(
    block:       dict,
    power_data:  list,
    time_data:   list,
    hr_data:     list,
    cad_data:    list,
    max_power:   float,
    is_interval: bool,
) -> dict:
    """
    Derive metrics for a single interval or recovery block from raw streams.

    Args:
        block:       dict with start_idx, end_idx, duration_s
        power_data:  full-ride power stream
        time_data:   full-ride time stream
        hr_data:     full-ride HR stream
        cad_data:    full-ride cadence stream
        max_power:   ride-level max power (used for intensity_pct_of_max)
        is_interval: True for work intervals, False for recoveries

    Returns:
        dict with avg/max/norm power, HR, cadence, snapshots, within_interval_analysis
    """
    s = block['start_idx']
    e = block['end_idx'] + 1

    t_vals = time_data[s:e]
    power = pd.Series(power_data[s:e], dtype=float).reindex(range(len(t_vals)))
    hr = pd.Series(hr_data[s:e], dtype=float).reindex(range(len(t_vals)))
    cadence = pd.Series(cad_data[s:e], dtype=float).reindex(range(len(t_vals)))
    power = power.where(power.ge(0))
    hr = hr.where(hr.gt(0))
    samples = pd.DataFrame({
        'power': power.to_numpy(), 'hr': hr.to_numpy(), 'cadence': cadence.to_numpy(),
    }, index=t_vals)
    p_vals = power.dropna()
    h_vals = hr.dropna()
    c_vals = cadence.dropna()
    start = time_data[s]
    end = start + block['duration_s']

    result = {
        'start_s': start,
        'end_s': end,
        'duration_s': block['duration_s'],
        'hr_at_end_bpm': end_heart_rate(samples['hr'], end, start),
    }

    if not p_vals.empty:
        # Include the block boundary for elapsed accounting without borrowing the next block's wattage.
        coverage = samples['power'].reindex(sorted(set(t_vals) | {end})).to_frame()
        rolling = rolling_power_30s(elapsed_samples(coverage)['power']).dropna()
        result['avg_power_w'] = round(float(p_vals.mean()), 0)
        result['max_power_w'] = round(float(p_vals.max()), 0)
        result['norm_power_w'] = round(float(rolling.pow(4).mean() ** 0.25), 0) if not rolling.empty else None
        if is_interval and max_power:
            result['intensity_pct_of_max'] = round(float(p_vals.max()) / max_power * 100, 1)

    if not h_vals.empty:
        result['avg_hr_bpm'] = round(float(h_vals.mean()), 0)
        result['max_hr_bpm'] = round(float(h_vals.max()), 0)

    if not c_vals.empty:
        result['avg_cadence_rpm'] = round(float(c_vals.mean()), 0)
        result['peak_cadence_rpm'] = round(float(c_vals.max()), 0)

    if is_interval and t_vals:
        snap_s       = snapshot_interval_s(block['duration_s'])
        snapshots = []
        # Group complete rows so missing signals never shift a later sample to an earlier bucket.
        for bucket, rows in samples.groupby((samples.index - start) // snap_s):
            means = rows.mean().dropna()
            if not means.empty:
                field_names = {'power': 'avg_power_w', 'hr': 'hr_bpm', 'cadence': 'cadence_rpm'}
                snapshots.append({
                    't_s': int(bucket * snap_s),
                    **{field_names[key]: round(float(value)) for key, value in means.items()},
                })
        result['snapshots'] = snapshots

        if len(snapshots) >= MIN_SNAPSHOTS_FOR_THIRDS:
            third = len(snapshots) // 3
            first = snapshots[:third]
            last  = snapshots[-third:]

            def _avg_field(snaps, field):
                vals = [s[field] for s in snaps if field in s]
                return round(sum(vals) / len(vals), 0) if vals else None

            target = h_vals.max() * 0.90
            reaching_target = samples.index[samples['hr'].ge(target)]
            first_cadence = _avg_field(first, 'cadence_rpm')
            last_cadence = _avg_field(last, 'cadence_rpm')
            cadence_change_pct = (
                round((last_cadence - first_cadence) / first_cadence * 100, 1)
                if first_cadence and last_cadence is not None else None
            )

            result['within_interval_analysis'] = {
                'power_first_third':   _avg_field(first, 'avg_power_w'),
                'power_last_third':    _avg_field(last,  'avg_power_w'),
                'hr_first_third':      _avg_field(first, 'hr_bpm'),
                'hr_last_third':       _avg_field(last,  'hr_bpm'),
                'cadence_first_third': _avg_field(first, 'cadence_rpm'),
                'cadence_last_third':  _avg_field(last,  'cadence_rpm'),
                'hr_lag_s': int(reaching_target[0] - start) if len(reaching_target) else None,
                'cadence_change_pct': cadence_change_pct,
            }

    return result


# ============================================================================ #
# Cross-rep summary                                                              #
# ============================================================================ #

END_HR_WINDOW_S = 5
LAP_BOUNDARY_TOLERANCE_S = 2


def end_heart_rate(hr: pd.Series, end_s: float, start_s: float) -> float | None:
    """Average positive raw HR samples in the final five elapsed seconds of a block."""
    samples = hr.loc[(hr.index >= max(start_s, end_s - END_HR_WINDOW_S)) & (hr.index < end_s)]
    samples = samples.loc[samples.gt(0)]
    return round(float(samples.mean()), 1) if not samples.empty else None


def paired_recoveries(intervals: list, recoveries: list) -> list[tuple[dict, dict]]:
    """Match only an unambiguous recovery between two consecutive retained reps."""
    by_rep = {}
    for recovery in recoveries:
        by_rep.setdefault(recovery.get('after_rep'), []).append(recovery)
    # Rounded lap durations and indexed start times may differ by a second.
    pairs = []
    for rep, next_rep in zip(intervals, intervals[1:]):
        candidates = by_rep.get(rep.get('rep_number'), []) if rep.get('rep_number') else []
        matches = [
            rest for rest in candidates
            if abs(rep['end_s'] - rest['start_s']) <= LAP_BOUNDARY_TOLERANCE_S
            and rest['start_s'] < rest['end_s']
            and abs(rest['end_s'] - next_rep['start_s']) <= LAP_BOUNDARY_TOLERANCE_S
            and rest.get('avg_power_w') is not None
        ]
        if len(matches) == 1:
            pairs.append((rep, matches[0]))
    return pairs


def compute_interval_summary(intervals: list, recoveries: list) -> dict:
    """
    Aggregate per-rep metrics across all intervals and recoveries.

    Args:
        intervals:   list of interval dicts (from compute_interval_metrics)
        recoveries:  list of recovery dicts (from compute_interval_metrics)

    Returns:
        dict with avg/max/decay fields across the session
    """
    if not intervals:
        return {}

    powers    = [iv.get('avg_power_w',      0) for iv in intervals]
    max_pows  = [iv.get('max_power_w',      0) for iv in intervals]
    cadences  = [iv.get('avg_cadence_rpm') for iv in intervals]
    peak_cads = [iv.get('peak_cadence_rpm') for iv in intervals]
    hr_avgs   = [iv.get('avg_hr_bpm')          for iv in intervals]
    hr_maxes  = [iv.get('max_hr_bpm')          for iv in intervals]
    durations = [iv.get('duration_s',       0) for iv in intervals]
    rest_durs = [r['duration_s'] for _, r in paired_recoveries(intervals, recoveries)]

    valid_max_pows  = [x for x in max_pows  if x is not None]
    valid_hr_maxes  = [x for x in hr_maxes  if x is not None]
    valid_peak_cads = [x for x in peak_cads if x is not None]

    summary: dict = {
        'avg_interval_duration_s':  round(sum(durations) / len(durations), 0),
        'avg_interval_power_w':     round(sum(powers) / len(powers), 0),
        'session_max_power_w':      max(valid_max_pows)  if valid_max_pows  else None,
        'power_decay_w':            round(powers[-1] - powers[0], 0)     if len(powers) > 1    else 0,
        'cadence_decay_rpm':        round(cadences[-1] - cadences[0], 0)
                                     if len(cadences) > 1 and None not in (cadences[0], cadences[-1])
                                     else None,
        'avg_hr_progression':       hr_avgs,
        'max_hr_progression':       hr_maxes,
        'avg_cadence_progression':  cadences,
        'peak_cadence_progression': peak_cads,
        'session_max_hr_bpm':       max(valid_hr_maxes)  if valid_hr_maxes  else None,
        'session_peak_cadence_rpm': max(valid_peak_cads) if valid_peak_cads else None,
    }

    if rest_durs:
        total_rest = sum(rest_durs)
        summary['avg_rest_duration_s'] = round(total_rest / len(rest_durs), 0)
        summary['work_to_rest_ratio']  = round(sum(durations) / total_rest, 2) if total_rest > 0 else None
    else:
        summary['avg_rest_duration_s'] = None
        summary['work_to_rest_ratio']  = None

    return summary


# ============================================================================ #
# Advanced metrics                                                               #
# ============================================================================ #

# Power pacing thresholds (decay as % of avg interval power)
POWER_PACING_VERY_STEADY_PCT = 3
POWER_PACING_STEADY_PCT      = 6
POWER_PACING_FADING_PCT      = 12

# Trend detection: % change between first and last third of a progression list.
TREND_RISING_PCT = 3
TREND_DECLINING_PCT = -3

# Benefit lookup by workout_type → interval_type
_BENEFIT_LOOKUP = {
    ('vo2',       'type_ii'): ('VO2max stimulus',        'aerobic power and repeatability'),
    ('vo2',       'type_i'):  ('VO2max stimulus',        'aerobic capacity'),
    ('vo2',       None):      ('VO2max stimulus',        'aerobic power'),
    ('threshold', 'type_i'):  ('FTP development',        'lactate threshold adaptation'),
    ('threshold', 'type_ii'): ('lactate threshold',      'high-intensity repeatability'),
    ('threshold', None):      ('FTP development',        'lactate threshold adaptation'),
    ('tempo',     None):      ('lactate clearance',      'aerobic efficiency'),
    ('endurance', None):      ('aerobic base development', 'fat oxidation'),
}


def _progression_trend(values: list) -> str | None:
    """Describe the direction across observed rep values when two or more are available."""
    valid = [v for v in (values or []) if v is not None]
    if len(valid) < 2:
        return None
    third     = max(1, len(valid) // 3)
    first_avg = sum(valid[:third]) / third
    last_avg  = sum(valid[-third:]) / third
    if first_avg == 0:
        return 'stable'
    pct = (last_avg - first_avg) / first_avg * 100
    if pct > TREND_RISING_PCT:
        return 'rising'
    if pct < TREND_DECLINING_PCT:
        return 'declining'
    return 'stable'


def compute_advanced_metrics(
    intervals:      list,
    recoveries:     list,
    summary:        dict,
    workout_type:   str,
    interval_type:  str,
    ftp:            float,
    max_hr:         float,
) -> dict:
    """
    Derive higher-level metrics from interval summary + athlete thresholds.

    Args:
        intervals:     per-rep interval dicts (from compute_interval_metrics)
        recoveries:    per-rep recovery dicts
        summary:       output of compute_interval_summary
        workout_type:  e.g. 'vo2', 'threshold', 'tempo', 'endurance'
        interval_type: e.g. 'type_i', 'type_ii', or None
        ftp:           athlete FTP in watts
        max_hr:        athlete max HR in bpm

    Returns:
        dict with execution_summary, benefit_assessment, flags
    """
    avg_power   = summary.get('avg_interval_power_w', 0)
    power_decay = summary.get('power_decay_w', 0)           # last - first rep (negative = fade)
    cad_decay   = summary.get('cadence_decay_rpm', 0)
    max_hr_sess = summary.get('session_max_hr_bpm')

    # --- execution_summary ---------------------------------------------------

    # Power pacing label from decay magnitude
    if avg_power and avg_power > 0:
        decay_pct = abs(power_decay) / avg_power * 100
    else:
        decay_pct = 0

    if decay_pct < POWER_PACING_VERY_STEADY_PCT:
        power_pacing = 'very steady'
    elif power_decay > 0:
        power_pacing = 'higher in last rep'
    elif decay_pct < POWER_PACING_STEADY_PCT:
        power_pacing = 'steady'
    elif decay_pct < POWER_PACING_FADING_PCT:
        power_pacing = 'fading'
    else:
        power_pacing = 'significant fade'

    hr_progression_label = _progression_trend(summary.get('avg_hr_progression', []))
    cadence_trend_label = _progression_trend(summary.get('avg_cadence_progression', []))

    recovery_results = []
    for rep, recovery in paired_recoveries(intervals, recoveries):
        work_hr = rep.get('hr_at_end_bpm')
        rest_hr = recovery.get('hr_at_end_bpm')
        recovery_results.append({
            'after_rep': rep['rep_number'],
            'duration_s': recovery['duration_s'],
            'avg_power_w': recovery.get('avg_power_w'),
            'work_end_hr_bpm': work_hr,
            'recovery_end_hr_bpm': rest_hr,
            'hr_drop_bpm': round(work_hr - rest_hr, 1) if work_hr is not None and rest_hr is not None else None,
        })
    recovery_power = [r['avg_power_w'] for r in recovery_results if r['avg_power_w'] is not None]

    # Max HR % of athlete max
    session_max_hr_pct = round(max_hr_sess / max_hr * 100, 1) if (max_hr_sess and max_hr) else None

    execution_summary = {
        'interval_count':             len(intervals),
        'avg_interval_duration_s':    summary.get('avg_interval_duration_s'),
        'avg_interval_power_w':       avg_power,
        'avg_interval_power_pct_ftp': round(avg_power / ftp * 100, 1) if (avg_power and ftp) else None,
        'power_pacing':               power_pacing,
        'power_decay_w':              power_decay,
        'session_max_power_w':        summary.get('session_max_power_w'),
        'session_max_hr_bpm':         max_hr_sess,
        'session_max_hr_pct':         session_max_hr_pct,
        'hr_progression':             hr_progression_label,
        'avg_end_hr_bpm_last_rep':    intervals[-1].get('hr_at_end_bpm') if intervals else None,
        'cadence_trend':              cadence_trend_label,
        'cadence_decay_rpm':          cad_decay,
        'recovery_power_w': round(sum(recovery_power) / len(recovery_power), 1) if recovery_power else None,
        'recoveries': recovery_results,
        'recovery_hr_window_s': END_HR_WINDOW_S,
        'work_to_rest_ratio':         summary.get('work_to_rest_ratio'),
    }

    # Workout prescriptions are not currently available from the activity source.
    flags = {'completed_as_intended': None}
    primary, secondary = _BENEFIT_LOOKUP.get((workout_type, interval_type)) or _BENEFIT_LOOKUP.get(
        (workout_type, None), ('aerobic development', 'fitness')
    )
    benefit_assessment = {
        'primary_benefit': primary,
        'secondary_benefit': secondary,
        'limiting_factor': None,
    }

    return {
        'execution_summary':  execution_summary,
        'benefit_assessment': benefit_assessment,
        'flags':              flags,
    }
