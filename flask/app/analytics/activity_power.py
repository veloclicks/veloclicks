import json
import logging
import numpy as np
import pandas as pd
from sqlalchemy.dialects.postgresql import insert
from typing import Dict, List, Optional

from app.models import db
from app.models.strava import Activity
from app.models.analytics import ActivityAnalytics
from app.profile.training_zones import get_user_zones
from app.models.training_zone import ZoneType
from app.analytics.activity_samples import aligned_samples, elapsed_samples
from app.strava.service import get_activity_streams, get_power_source

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------------------
#
#                                     POWER CURVE
#
# --------------------------------------------------------------------------------------

#
# Workout which power checkpoints to show when displaying the power curve - rather than continuous
#
def _generate_power_curve_durations(activity_duration_seconds: int) -> List[int]:
    """
    Generate list of durations (in seconds) for power curve calculation.
    Optimized for real-world ride distribution and Lambda performance:
    - 0-20min: every 1s (1,200 points) - FTP estimation critical zone
    - 20min-2hr: every 5s (1,200 points) - most common ride lengths
    - 2hr-6hr: every 2min (120 points) - weekend long rides

    Maximum supported duration: 6 hours
    """
    durations = []
    six_hours = 6 * 3600

    twenty_min = 20 * 60
    if activity_duration_seconds >= 1:
        phase1_end = min(activity_duration_seconds, twenty_min)
        durations.extend(range(1, phase1_end + 1))

    two_hours = 2 * 3600
    if activity_duration_seconds > twenty_min:
        phase2_end = min(activity_duration_seconds, two_hours)
        durations.extend(range(twenty_min + 5, phase2_end + 1, 5))

    if activity_duration_seconds > two_hours:
        phase3_end = min(activity_duration_seconds, six_hours)
        durations.extend(range(two_hours + 120, phase3_end + 1, 120))

    return durations


#
# for an agent
#
def get_key_power_curve_durations(power_curve: Dict[int, float]) -> Dict[int, float]:
    """
    Filter power curve data to return only key durations for analysis.
    Reduces token usage when sending data to LLM agents while preserving
    the most important data points for training analysis.
    """
    key_durations = [
        5, 10, 15, 30,
        60, 120, 180, 300,
        480, 600, 720, 900, 1200,
        1800, 2400, 3600, 5400, 7200,
        10800, 14400, 18000, 21600
    ]

    filtered_curve = {}
    for duration in key_durations:
        if duration in power_curve:
            filtered_curve[duration] = power_curve[duration]

    logger.info(f"Filtered power curve from {len(power_curve)} to {len(filtered_curve)} key data points")
    return filtered_curve

POWER_METRICS_VERSION = 2


def read_power_metric(raw: str | None) -> dict | None:
    """Return current cached values, or None for unversioned/stale data."""
    if raw:
        try:
            cached = json.loads(raw)
        except (TypeError, ValueError):
            return None
        if isinstance(cached, dict) and cached.get('version') == POWER_METRICS_VERSION:
            values = cached.get('values')
            return values if isinstance(values, dict) else None
    return None


def _pack_metric(values: dict) -> str:
    """Wrap persisted values while keeping API maps independent of storage."""
    return json.dumps({'version': POWER_METRICS_VERSION, 'values': values})


def best_power_by_duration(power: pd.Series) -> dict[int, float]:
    """Find best average watts in fully covered elapsed-time windows, up to six hours."""
    if power.empty or not power.notna().any():
        return {}
    watts = power.to_numpy(dtype=float)
    valid = np.isfinite(watts)
    energy = np.cumsum(np.r_[0.0, np.where(valid, watts, 0)])
    missing = np.cumsum(np.r_[0, ~valid])
    curve = {}
    for duration in _generate_power_curve_durations(len(watts)):
        covered = missing[duration:] == missing[:-duration]
        if not covered.any():
            break
        window_energy = energy[duration:] - energy[:-duration]
        curve[duration] = round(float(window_energy[covered].max() / duration), 2)
    return curve


def zone_seconds(signal: pd.Series, zones: list[dict]) -> tuple[dict, int | None]:
    """Return exclusive zone seconds and a separate, overlapping sweet spot total."""
    seconds = signal.value_counts()
    unassigned = seconds.copy()
    distribution = {}
    sweet_spot_s = None
    for zone in zones:
        name = zone['name']
        source = seconds if name == 'sweet_spot' else unassigned
        within = (source.index >= zone['min_value']) & (source.index < zone['max_value'])
        total = int(source.loc[within].sum())
        if name == 'sweet_spot':
            sweet_spot_s = total
        else:
            distribution[name] = total
            unassigned = unassigned.loc[~within]
    return distribution, sweet_spot_s


def calculate_hr_distribution(user_id: int, activity_id: int) -> dict | None:
    """Return elapsed HR zone seconds when a time stream is available."""
    streams = get_activity_streams(user_id, activity_id, ['heartrate', 'time'])
    if not streams or 'time' not in streams:
        return None
    samples = aligned_samples(streams, {'hr_bpm': 'heartrate'}, measured=False)
    elapsed = elapsed_samples(samples)
    return zone_seconds(elapsed['hr_bpm'], get_user_zones(user_id, ZoneType.HEART_RATE))[0]


def calculate_power_metrics(user_id: int, activity_id: int) -> dict:
    """Calculate and persist versioned measured-power metrics for an owned ride."""
    unavailable = {'power_curve': None, 'time_in_zones': None, 'sweet_spot_s': None}
    activity = Activity.query.filter_by(id=activity_id, user_id=user_id).first()
    if not activity:
        return unavailable

    source = get_power_source(user_id, activity_id, activity.average_watts)
    if source == 'unavailable':
        return unavailable
    if source == 'estimated':
        return {'power_curve': {}, 'time_in_zones': {}, 'sweet_spot_s': None, 'power_source': source}
    streams = get_activity_streams(user_id, activity_id, ['watts', 'time'])
    if not streams or not streams.get('time', {}).get('data'):
        return unavailable
    samples = aligned_samples(streams, {'power_w': 'watts'}, measured=True)
    power = elapsed_samples(samples, int(activity.elapsed_time or 0))['power_w']
    zones, sweet_spot = zone_seconds(power, get_user_zones(user_id, ZoneType.POWER))
    curve = best_power_by_duration(power) if (activity.moving_time or 0) <= 6 * 3600 else {}
    try:
        values = {
            'power_curve_data': _pack_metric(curve),
            'time_in_zones': _pack_metric(zones if power.notna().any() else {}),
        }
        statement = insert(ActivityAnalytics).values(activity_id=activity_id, user_id=user_id, **values)
        db.session.execute(statement.on_conflict_do_update(
            index_elements=[ActivityAnalytics.activity_id], set_=values,
            where=ActivityAnalytics.user_id == user_id,
        ))
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Could not persist power metrics for activity %s", activity_id)
        return unavailable
    return {
        'power_curve': curve,
        'time_in_zones': zones if power.notna().any() else {},
        'sweet_spot_s': sweet_spot if power.notna().any() else None,
        'power_source': source,
    }
