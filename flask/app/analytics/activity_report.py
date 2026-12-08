"""
Endurance ride reporting: generates time-series snapshots for analysis.

For interval session structure and classification, see activity_classifier.py.
"""

import json
import logging
import os
from typing import Optional

import pandas as pd

from app.analytics.activity_samples import aligned_samples, elapsed_samples, rolling_power_30s
from app.strava.service import get_activity_streams, get_power_source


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
# Endurance / long ride report                                                   #
# ============================================================================ #

REPORT_STREAMS = [
    'time', 'distance', 'altitude', 'velocity_smooth', 'heartrate',
    'cadence', 'watts', 'grade_smooth', 'moving',
]

REPORT_COLUMNS = {
    'distance_m': 'distance',
    'speed_ms': 'velocity_smooth',
    'hr_bpm': 'heartrate',
    'cadence_rpm': 'cadence',
    'power_w': 'watts',
    'gradient_pct': 'grade_smooth',
    'altitude_m': 'altitude',
    'moving': 'moving',
}


def generate_activity_report(user_id: int, activity_id: int, interval_seconds: int = 900) -> Optional[pd.DataFrame]:
    """Retrieve streams and return an elapsed-time block report."""
    streams = get_activity_streams(user_id, activity_id, stream_types=REPORT_STREAMS)
    measured = bool(streams and 'watts' in streams
                    and get_power_source(user_id, activity_id) == 'measured')
    return build_activity_report(streams or {}, interval_seconds, measured=measured)


def build_activity_report(
    streams: dict, interval_seconds: int, *, measured: bool, per_second: pd.DataFrame | None = None,
) -> Optional[pd.DataFrame]:
    """Build report blocks from aligned samples and shared elapsed coverage."""
    samples = aligned_samples(streams, REPORT_COLUMNS, measured=measured)
    if samples.empty:
        return None
    df = samples.reset_index()
    df['speed_kph'] = df['speed_ms'] * 3.6

    if per_second is None:
        per_second = elapsed_samples(samples)
    seconds = per_second.index
    coverage = pd.DataFrame({
        'power_data_s': per_second['power_w'].notna(),
        'hr_data_s': per_second['hr_bpm'].notna(),
        'moving_time_s': per_second['moving'].eq(True),
    }).groupby(seconds // interval_seconds).sum()
    coverage = coverage.loc[coverage.any(axis=1)]
    rolling_fourth_power = rolling_power_30s(per_second['power_w']).pow(4)
    np_by_block = rolling_fourth_power.groupby(
        seconds // interval_seconds
    ).mean().pow(0.25)

    df['interval_idx'] = (df['elapsed_s'] // interval_seconds).astype(int)

    agg = df.groupby('interval_idx').agg(
        avg_power_w      = ('power_w',       'mean'),
        max_power_w      = ('power_w',       'max'),
        avg_hr_bpm       = ('hr_bpm',        'mean'),
        max_hr_bpm       = ('hr_bpm',        'max'),
        avg_cadence_rpm  = ('cadence_rpm',   'mean'),
        max_cadence_rpm  = ('cadence_rpm',   'max'),
        avg_speed_kph    = ('speed_kph',     'mean'),
        max_speed_kph    = ('speed_kph',     'max'),
        avg_gradient_pct = ('gradient_pct',  'mean'),
        max_gradient_pct = ('gradient_pct',  'max'),
        elapsed_start_s  = ('elapsed_s',     'min'),
    ).join(coverage, how='outer')
    agg['norm_power_w'] = np_by_block
    agg['elapsed_start_s'] = agg['elapsed_start_s'].fillna(agg.index.to_series() * interval_seconds)
    agg[['power_data_s', 'hr_data_s', 'moving_time_s']] = agg[
        ['power_data_s', 'hr_data_s', 'moving_time_s']
    ].fillna(0)
    agg = agg.rename_axis('interval_idx').reset_index()

    # moving_time_s: null if Strava didn't provide the stream (sum of all-NaN = 0, indistinguishable from stopped)
    if 'moving' not in streams:
        agg['moving_time_s'] = float('nan')

    if df['distance_m'].notna().any():
        dist = df.groupby('interval_idx')['distance_m'].agg(['min', 'max'])
        agg['distance_km'] = ((dist['max'] - dist['min']) / 1000).reindex(agg['interval_idx']).to_numpy()
    else:
        agg['distance_km'] = float('nan')

    if df['altitude_m'].notna().any():
        def elevation_gain(altitudes: pd.Series) -> float:
            deltas = altitudes.diff().dropna()
            return deltas[deltas > 0].sum()
        elev = df.groupby('interval_idx', group_keys=False)['altitude_m'].apply(elevation_gain)
        agg['elevation_gain_m'] = elev.reindex(agg['interval_idx']).to_numpy()
    else:
        agg['elevation_gain_m'] = float('nan')

    def fmt_interval(start_s: float) -> str:
        start = int(start_s // interval_seconds) * interval_seconds
        end   = start + interval_seconds
        return f"{start // 3600}:{start % 3600 // 60:02d}:{start % 60:02d}-{end // 3600}:{end % 3600 // 60:02d}:{end % 60:02d}"

    agg['interval']    = agg['elapsed_start_s'].apply(fmt_interval)
    agg['elapsed_min'] = (agg['elapsed_start_s'] // 60).astype(int)

    round_map = {
        'avg_power_w': 0, 'max_power_w': 0, 'norm_power_w': 0,
        'avg_hr_bpm': 0, 'max_hr_bpm': 0,
        'avg_cadence_rpm': 0, 'max_cadence_rpm': 0,
        'avg_speed_kph': 1, 'max_speed_kph': 1,
        'avg_gradient_pct': 1, 'max_gradient_pct': 1,
        'distance_km': 2, 'elevation_gain_m': 0,
        'moving_time_s': 0, 'power_data_s': 0, 'hr_data_s': 0,
    }
    for col, decimals in round_map.items():
        if col in agg.columns:
            agg[col] = agg[col].round(decimals)

    cols = [
        'interval', 'elapsed_start_s', 'elapsed_min', 'distance_km', 'moving_time_s',
        'avg_power_w', 'max_power_w', 'norm_power_w', 'power_data_s',
        'avg_hr_bpm', 'max_hr_bpm', 'hr_data_s',
        'avg_cadence_rpm', 'max_cadence_rpm',
        'avg_speed_kph', 'max_speed_kph',
        'avg_gradient_pct', 'max_gradient_pct', 'elevation_gain_m',
    ]
    result = agg[cols].copy()
    whole_ride_fourth_power = rolling_fourth_power.mean()
    result.attrs['norm_power_w'] = (round(float(whole_ride_fourth_power ** 0.25))
                                    if pd.notna(whole_ride_fourth_power) else None)
    logging.info(f"generate_activity_report() generated {len(result)} intervals")
    return result


def report_to_json(
    df:          pd.DataFrame,
    activity_id: Optional[str] = None,
    pretty:      bool = True,
) -> str:
    """Serialise an activity report DataFrame to a JSON string."""
    if df is None or df.empty:
        logging.warning("report_to_json() received empty or None DataFrame")
        return ""

    def _safe(val):
        try:
            if pd.isna(val):
                return None
        except (TypeError, ValueError):
            pass
        return val

    intervals = [{k: _safe(v) for k, v in row.items()} for row in df.to_dict(orient='records')]

    def _col_mean(col, decimals=0):
        if col not in df.columns or df[col].isna().all():
            return None
        return round(float(df[col].mean()), decimals)

    def _col_sum(col, decimals=0):
        if col not in df.columns or df[col].isna().all():
            return None
        return round(float(df[col].sum()), decimals)

    def _col_max(col, decimals=0):
        if col not in df.columns or df[col].isna().all():
            return None
        return round(float(df[col].max()), decimals)

    summary = {
        'total_distance_km':      _col_sum('distance_km', decimals=2),
        'total_elevation_gain_m': _col_sum('elevation_gain_m'),
        'avg_power_w':            _col_mean('avg_power_w'),
        'norm_power_w':           df.attrs.get('norm_power_w'),
        'avg_hr_bpm':             _col_mean('avg_hr_bpm'),
        'max_hr_bpm':             _col_max('max_hr_bpm'),
        'avg_cadence_rpm':        _col_mean('avg_cadence_rpm'),
        'avg_speed_kph':          _col_mean('avg_speed_kph', decimals=1),
    }

    payload = {
        **({"activity_id": str(activity_id)} if activity_id is not None else {}),
        "interval_count": len(df),
        "intervals":      intervals,
        "summary":        summary,
    }

    indent = 2 if pretty else None
    return json.dumps(payload, indent=indent, cls=_NumpyEncoder)


def generate_activity_report_json(
    user_id:     str,
    activity_id: str,
    pretty:      bool = True,
    output_dir:  Optional[str] = None,
    interval_seconds: int = 900,
) -> str:
    """Fetch streams, build report, return JSON. Optionally write to file."""
    df = generate_activity_report(user_id, activity_id, interval_seconds=interval_seconds)
    if df is None:
        return ""
    result = report_to_json(df, activity_id=activity_id, pretty=pretty)
    if result and output_dir:
        try:
            os.makedirs(output_dir, exist_ok=True)
            filepath = os.path.join(output_dir, f"{activity_id}.json")
            with open(filepath, 'w', encoding='utf-8') as f:
                f.write(result)
        except Exception as e:
            logging.error(f"generate_activity_report_json() failed to write file: {e}")
    return result
