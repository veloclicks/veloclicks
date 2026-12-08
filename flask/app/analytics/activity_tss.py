import logging
import numpy as np
from typing import Optional

from app.models import db
from app.models.strava import Activity
from app.analytics.activity_samples import aligned_samples, elapsed_samples
from app.strava.service import get_activity_streams, get_power_source

logger = logging.getLogger(__name__)


def power_tss(normalized_power: float | None, ftp: float | None, moving_s: float | None) -> float | None:
    """Calculate TSS from verified measured normalized power and moving seconds."""
    if normalized_power is None or not ftp or ftp <= 0 or not moving_s or moving_s <= 0:
        return None
    return round(float(moving_s) / 3600 * (float(normalized_power) / float(ftp)) ** 2 * 100, 1)


def calculate_tss(user_id: int, activity_id: int, calculation_method: str = 'power') -> Optional[float]:
    """
    Calculate Training Stress Score (TSS) for an activity.

    Power-based TSS formula (matches TrainerRoad calculation):
    TSS = (duration_seconds × NP × IF) / (FTP × 3600) × 100
    where IF = NP / FTP

    This is the preferred method when power data is available and closely matches
    TrainerRoad's TSS calculations (typically within 2-4%).

    Heart rate-based TSS (TRIMP method):
    - For each second: TRIMP += duration * HR_fraction * exp_factor
    - HR_fraction = (HR - resting_HR) / (max_HR - resting_HR)
    - exp_factor = exp(1.92 * HR_fraction) for males, exp(1.67 * HR_fraction) for females

    Note: HR-based TSS may produce values significantly different from power-based calculations.

    Args:
        user_id: ID of the user (for authorization checks)
        activity_id: ID of the activity to analyze
        calculation_method: Method to use - 'power' or 'hr'

    Returns:
        TSS value as float, 0.0 if no data exists, or None if calculation failed
    """
    try:
        activity = Activity.query.filter_by(id=activity_id, user_id=user_id).first()
        if not activity:
            logger.error(f"Activity {activity_id} not found for user {user_id}")
            return None

        from app.models.user import User
        user = User.query.filter_by(id=user_id).first()
        if not user:
            logger.error(f"User {user_id} not found")
            return None

        if calculation_method == 'power':
            if get_power_source(user_id, activity_id, activity.average_watts) != 'measured':
                return None
            result = power_tss(activity.weighted_average_watts, user.ftp, activity.moving_time)
            if result is not None:
                activity.tss = result
                db.session.commit()
            return result
        if calculation_method != 'hr':
            logger.error("Invalid calculation_method: %s", calculation_method)
            return None

        streams = get_activity_streams(user_id, activity_id, ['heartrate', 'time'])
        if not streams or 'heartrate' not in streams or 'time' not in streams:
            activity.tss = 0.0
            db.session.commit()
            logger.warning(f"No heart rate data available for activity {activity_id}")
            return 0.0

        samples = aligned_samples(streams, {'hr': 'heartrate'}, measured=False)
        hr_data = elapsed_samples(samples, int(activity.elapsed_time or 0))['hr'].dropna()

        if not user.max_heart_rate or not user.resting_heart_rate or user.max_heart_rate <= user.resting_heart_rate:
            logger.warning(f"User {user_id} missing max_heart_rate or resting_heart_rate")
            activity.tss = 0.0
            db.session.commit()
            return 0.0

        max_hr = float(user.max_heart_rate)
        resting_hr = float(user.resting_heart_rate)
        exp_multiplier = 1.92 if user.sex in ['Male', 'M', None] else 1.67

        trimp_total = 0.0
        for hr in hr_data:
            hr_fraction = (hr - resting_hr) / (max_hr - resting_hr)
            hr_fraction = max(0.0, min(1.2, hr_fraction))
            exp_factor = np.exp(exp_multiplier * hr_fraction)
            trimp_total += 1.0 * hr_fraction * exp_factor

        tss = trimp_total / 60.0
        activity.tss = round(tss, 1)
        db.session.commit()

        logger.info(f"Calculated TSS for activity {activity_id}: {tss:.1f}")
        return round(tss, 1)

    except Exception as e:
        logger.error(f"Error calculating TSS for activity {activity_id}: {str(e)}")
        db.session.rollback()
        return None
