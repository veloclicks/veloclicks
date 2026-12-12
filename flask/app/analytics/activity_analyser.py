"""
Activity analysis: classification and metric extraction.

Single entry point `analyse_activity` that fetches all required data,
delegates to the appropriate analytics modules, and persists results to DB.

mode='structure': classify workout type, persist classification_data.
mode='full':      structure + extract metrics at appropriate frequency,
                  persist execution_data.
mode='llm':       full + assemble a stripped-down, token-efficient payload
                  ready to send to an LLM for coaching feedback.

AI coaching is handled separately in app.ai_coach.
"""

import json
import logging

from sqlalchemy.dialects.postgresql import insert

from app.models.db import db
from app.models.strava import Activity
from app.models.analytics import ActivityAnalytics
from app.models.ai_coach import ActivityInsight
from app.strava.strava_client import StravaFailure
from app.models.user import User
from app.analytics import activity_report as activity_report_module
from app.analytics import activity_classifier
from app.analytics.activity_derivations import compute_advanced_metrics
from app.analytics import activity_tss
from app.analytics import activity_power
from app.analytics.activity_samples import aligned_samples, elapsed_samples
from app.models.training_zone import ZoneType
from app.profile.training_zones import get_user_zones
from app.strava.service import get_activity_streams, get_power_source

logger = logging.getLogger(__name__)

DETAILED_MAX_DURATION_S = 120 * 60   # rides up to this length get fine-grained time_series blocks
DETAILED_BLOCK_S        = 30
DEFAULT_BLOCK_S         = 15 * 60


def _block_seconds(activity) -> int:
    """30s blocks for rides <= 120 min, otherwise 15-min blocks."""
    secs = int(activity.elapsed_time or activity.moving_time or 0)
    return DETAILED_BLOCK_S if secs <= DETAILED_MAX_DURATION_S else DEFAULT_BLOCK_S


def _get_or_create_analytics(activity_id, user_id):
    """Get or create an ActivityAnalytics record for the given activity."""
    query = ActivityAnalytics.query.filter_by(activity_id=activity_id, user_id=user_id)
    analytics = query.first()
    if not analytics:
        # Summary and coaching can prepare the same ride concurrently.
        db.session.execute(insert(ActivityAnalytics).values(activity_id=activity_id, user_id=user_id)
                           .on_conflict_do_nothing(index_elements=[ActivityAnalytics.activity_id]))
        analytics = query.one()
    return analytics


def _invalidate_coaching(analytics):
    """Invalidate generated coaching for the owner within a successful refresh transaction."""
    analytics.coaching_payload = None
    ActivityInsight.query.filter_by(activity_id=analytics.activity_id, user_id=analytics.user_id,
                                    insight_type="ACTIVITY_INSIGHT").delete()


def analyse_activity(user_id: int, activity_id: int, mode: str = 'structure', *, recalculate=False) -> dict:
    """
    Classify an activity into a type and then extract key metrics that can be used by LLM to interpret to a user in natural language.

    Args:
        user_id:     User ID
        activity_id: Activity ID
        mode:        'structure' — classify and return structured data
                     'full'     — structure + extract metrics at appropriate frequency
                     'llm'      — full + assemble token-efficient LLM payload

    Returns:
        dict with keys:
          success         bool
          error           str (on failure)
          identification  dict  (always present on success)
          metrics         dict  (mode='full' only)
          console_summary dict  (compact subset for console display)
    """
    if recalculate and mode == 'llm':
        raise ValueError("Recalculation requires deterministic analytics.")
    strict = {"strict": True} if recalculate else {}
    user = db.session.get(User, user_id)
    if not user:
        return {'success': False, 'error': f'User {user_id} not found'}

    activity = Activity.query.filter_by(id=activity_id, user_id=user_id).first()
    if not activity:
        return {'success': False, 'error': f'Activity {activity_id} not found for user {user_id}'}

    ftp    = float(user.ftp)            if user.ftp            else None
    max_hr = float(user.max_heart_rate) if user.max_heart_rate else None
    activity_date = activity.start_date_local.strftime('%Y-%m-%d') if activity.start_date_local else None

    try:
        power_source = get_power_source(user_id, activity_id, activity.average_watts, **strict)
        streams = None
        if mode != 'structure':
            streams = get_activity_streams(user_id, activity_id, activity_report_module.REPORT_STREAMS, **strict) or {}
            if recalculate and not streams.get("time", {}).get("data"):
                raise StravaFailure("streams_unavailable")
        classified = activity_classifier.classify_activity(
            user_id, activity_id, power_source=power_source, streams=streams, **strict,
        )
        classification  = classified['classification']
        evidence        = classified['evidence']
        evidence_detail = classified['evidence_detail']
        workout_type    = classification['workout_type']
        is_interval = bool(evidence_detail and evidence_detail.get('sets'))

        identification = {
            'activity_id':     str(activity_id),
            'activity_name':   activity.name,
            'activity_date':   activity_date,
            'athlete':         {'ftp': ftp, 'max_hr': max_hr},
            'power_source':    power_source,
            'classification':  classification,
            'evidence':        evidence,
            'evidence_detail': evidence_detail or None,
        }

        if not recalculate or mode == 'structure':
            analytics = _get_or_create_analytics(activity_id, user_id)
            analytics.classification_data = json.dumps(identification)
            if recalculate:
                _invalidate_coaching(analytics)
            db.session.commit()

    except StravaFailure as error:
        db.session.rollback()
        return {'success': False, 'error': f'Strava detail unavailable ({error.reason})',
                'provider_error': error.reason, 'retry_after_s': error.retry_after}

    except Exception as e:
        db.session.rollback()
        logger.error(f'analyse_activity() classification failed for {activity_id}: {e}')
        return {'success': False, 'error': f'Classification failed: {e}'}

    console_summary_keys = ['activity_id', 'activity_name', 'activity_date', 'athlete', 'classification', 'evidence']
    console_summary = {k: identification[k] for k in console_summary_keys if k in identification}

    result = {
        'success':         True,
        'identification':  identification,
        'console_summary': console_summary,
    }

    if mode == 'structure':
        return result

    try:
        elapsed = int(activity.elapsed_time or 0)
        aligned = aligned_samples(streams, activity_report_module.REPORT_COLUMNS, measured=power_source == 'measured')
        per_second = elapsed_samples(aligned, elapsed)
        if recalculate and aligned.empty:
            raise StravaFailure("streams_unavailable")
        coverage = _ride_coverage(user_id, per_second, elapsed)
        if is_interval:
            metrics_payload = evidence_detail or {}

            sets       = metrics_payload.get('sets', [])
            intervals  = [iv for s in sets for iv in s.get('intervals',  [])]
            recoveries = [r  for s in sets for r  in s.get('recoveries', [])]
            summary    = metrics_payload.get('summary', {})
            if intervals and summary:
                advanced = compute_advanced_metrics(
                    intervals      = intervals,
                    recoveries     = recoveries,
                    summary        = summary,
                    workout_type   = workout_type,
                    interval_type  = classification.get('interval_type'),
                    ftp            = ftp,
                    max_hr         = max_hr,
                )
                metrics_payload = {**metrics_payload, **advanced}
        else:
            metrics_payload = {}

        if not is_interval or _block_seconds(activity) == DETAILED_BLOCK_S:
            report = activity_report_module.build_activity_report(
                streams, _block_seconds(activity), measured=power_source == 'measured', per_second=per_second,
            )
            if report is not None:
                metrics_payload = {**metrics_payload, **json.loads(activity_report_module.report_to_json(report))}
        metrics_payload['coverage'] = coverage

        metrics = {
            'activity_id':   str(activity_id),
            'activity_name': activity.name,
            'activity_date': activity_date,
            'data':          metrics_payload,
        }

        if recalculate:
            # Stage both evidence documents and the dependent cache invalidation together.
            analytics = _get_or_create_analytics(activity_id, user_id)
            analytics.classification_data = json.dumps(identification)
            _invalidate_coaching(analytics)
        analytics.execution_data = json.dumps(metrics)
        db.session.commit()

        result['metrics'] = metrics

    except StravaFailure as error:
        db.session.rollback()
        return {'success': False, 'error': f'Strava detail unavailable ({error.reason})',
                'provider_error': error.reason, 'retry_after_s': error.retry_after}
    except Exception as e:
        db.session.rollback()
        logger.error(f'analyse_activity() metric extraction failed for {activity_id}: {e}')
        return {'success': False, 'error': f'Metric extraction failed: {e}'}

    if mode == 'full':
        return result

    # ---------------------------------------------------------------------- #
    # LLM payload assembly (llm mode)                                          #
    # ---------------------------------------------------------------------- #
    try:
        curve = {}
        if (activity.moving_time or 0) <= 6 * 3600:
            curve = activity_power.best_power_by_duration(per_second['power_w'])
        llm_payload = _build_llm_payload(activity, identification, metrics_payload, curve)
        result['llm_payload'] = llm_payload
    except Exception as e:
        logger.error(f'analyse_activity() llm payload assembly failed for {activity_id}: {e}')
        return {'success': False, 'error': f'LLM payload assembly failed: {e}'}

    return result


def _ride_coverage(user_id: int, seconds, elapsed_s: int) -> dict:
    """Reconcile coverage, classified seconds and uncovered elapsed time per signal."""
    coverage = {}
    for name, column, zone_type in (
        ('power', 'power_w', ZoneType.POWER), ('hr', 'hr_bpm', ZoneType.HEART_RATE),
    ):
        signal = seconds[column]
        valid = int(signal.notna().sum())
        zones, sweet_spot = activity_power.zone_seconds(
            signal, get_user_zones(user_id, zone_type) if valid else [],
        )
        classified = sum(zones.values())
        coverage[name] = {
            'covered_s': valid,
            'classified_s': classified,
            'unclassified_s': valid - classified,
            'missing_s': elapsed_s - valid if elapsed_s else None,
            'zones_s': zones,
        }
        if name == 'power':
            coverage[name]['sweet_spot_s'] = sweet_spot
    return coverage


def _duration_label(seconds: int) -> str:
    """Convert a duration in seconds to a readable label: 15 → '15s', 300 → '5min', 3600 → '1hr', 5400 → '90min'."""
    if seconds < 60:
        return f"{seconds}s"
    elif seconds < 3600 or seconds % 3600 != 0:
        return f"{seconds // 60}min"
    else:
        return f"{seconds // 3600}hr"


def _zones_with_pct(zones_dict: dict) -> tuple:
    """Return (zones_s dict, zones_pct dict) from a {zone_name: seconds} dict."""
    total = sum(v for v in zones_dict.values() if isinstance(v, (int, float)))
    pct = {
        k: round(v / total * 100, 1) if total > 0 else 0.0
        for k, v in zones_dict.items()
    }
    return zones_dict, pct


def _pw_hr_decoupling(segments: list) -> float | None:
    """
    Aerobic decoupling: difference in Pw:HR ratio between first and second half.
    Positive = HR drifted up relative to power (fatigue / heat / dehydration).
    """
    valid = [s for s in segments if s.get('avg_power_w') and s.get('avg_hr_bpm')]
    if len(valid) < 4:
        return None
    mid = len(valid) // 2
    first, second = valid[:mid], valid[mid:]

    def _ratio(segs):
        p = sum(s['avg_power_w'] for s in segs) / len(segs)
        h = sum(s['avg_hr_bpm'] for s in segs) / len(segs)
        return p / h if h > 0 else None

    r1, r2 = _ratio(first), _ratio(second)
    if r1 and r2 and r1 > 0:
        return round((r1 - r2) / r1 * 100, 1)
    return None


def _build_llm_payload(activity, identification: dict, data: dict, curve: dict) -> dict:
    """
    Assemble a stripped-down, token-efficient payload for LLM coaching.
    """
    classification = identification.get('classification', {})
    athlete        = identification.get('athlete', {})
    ftp            = athlete.get('ftp')

    secs = int(activity.elapsed_time or activity.moving_time or 0)
    duration_str = f"{secs // 3600}h {(secs % 3600) // 60}m"

    # ------------------------------------------------------------------ #
    # Whole-ride metrics                                                    #
    # ------------------------------------------------------------------ #
    power_source = identification['power_source']
    measured = power_source == 'measured'
    np_w = float(activity.weighted_average_watts) if measured and activity.weighted_average_watts is not None else None
    avg_w = float(activity.average_watts) if measured and activity.average_watts is not None else None
    coverage = data['coverage']
    vi     = round(np_w / avg_w, 3)                 if np_w is not None and avg_w and avg_w > 0   else None
    if_val = round(np_w / ftp, 3)                   if np_w is not None and ftp and ftp > 0       else None

    def _ms_to_kph(ms):
        return round(float(ms) * 3.6, 1) if ms is not None else None

    def _int_or_none(val):
        return int(round(float(val))) if val is not None else None

    whole_ride_metrics = {
        'activity_duration_s': int(activity.elapsed_time) if activity.elapsed_time else secs,
        'moving_time_s':       int(activity.moving_time) if activity.moving_time else None,
        'power_data_s':        coverage['power']['covered_s'],
        'hr_data_s':           coverage['hr']['covered_s'],
        'power_source':        power_source,
        'avg_power_w':         _int_or_none(avg_w),
        'estimated_avg_power_w': _int_or_none(activity.average_watts) if power_source == 'estimated' else None,
        'normalised_power_w':  _int_or_none(np_w),
        'max_power_w':         _int_or_none(activity.max_watts) if measured else None,
        'avg_hr_bpm':         _int_or_none(activity.average_heartrate),
        'max_hr_bpm':         _int_or_none(activity.max_heartrate),
        'avg_cadence_rpm':    _int_or_none(activity.average_cadence),
        'avg_speed_kph':      _ms_to_kph(activity.average_speed),
        'max_speed_kph':      _ms_to_kph(activity.max_speed),
        'elevation_gain_m':   _int_or_none(activity.total_elevation_gain),
        'variability_index':  vi,
        'intensity_factor':   if_val,
        'tss':                activity_tss.power_tss(np_w, ftp, activity.moving_time),
    }

    payload = {
        'activity': {
            'name':     activity.name,
            'date':     identification.get('activity_date'),
            'type':     activity.type,
            'duration': duration_str,
        },
        'athlete': {
            'ftp_w':      ftp,
            'max_hr_bpm': athlete.get('max_hr'),
        },
        'whole_ride_metrics': whole_ride_metrics,
        'classification':     classification,
    }

    # ------------------------------------------------------------------ #
    # Power curve                                                           #
    # ------------------------------------------------------------------ #
    if curve:
        payload['power_curve'] = [
            {'duration': _duration_label(k), 'watts': v}
            for k, v in sorted(activity_power.get_key_power_curve_durations(curve).items())
        ]

    payload['coverage'] = {
        name: {key: value for key, value in signal.items() if key != 'zones_s'}
        for name, signal in coverage.items()
    }
    for name, signal in coverage.items():
        if signal['zones_s']:
            zones, percentages = _zones_with_pct(signal['zones_s'])
            payload[f'time_in_{name}_zones_s'] = zones
            payload[f'time_in_{name}_zones_pct'] = percentages

    # ------------------------------------------------------------------ #
    # Interval session or endurance time-series                             #
    # ------------------------------------------------------------------ #
    REP_KEEP   = {'rep_number', 'duration_s', 'avg_power_w', 'avg_hr_bpm', 'hr_at_end_bpm', 'avg_cadence_rpm'}
    WIA_KEEP   = {'hr_lag_s', 'cadence_change_pct'}
    ES_DROP    = {'avg_interval_power_w', 'session_max_power_w', 'avg_end_hr_bpm_last_rep', 'recovery_power_w'}

    block_s = _block_seconds(activity)

    if data.get('sets'):
        reps = []
        for s in data.get('sets', []):
            for iv in s.get('intervals', []):
                rep = {k: v for k, v in iv.items() if k in REP_KEEP}
                wia = iv.get('within_interval_analysis', {})
                if wia:
                    rep['within_interval_analysis'] = {k: v for k, v in wia.items() if k in WIA_KEEP}
                reps.append(rep)

        raw_es    = data.get('execution_summary') or {}
        raw_flags = data.get('flags') or {}

        payload['interval_session'] = {
            'reps':               reps,
            'execution_summary':  {k: v for k, v in raw_es.items()    if k not in ES_DROP},
            'benefit_assessment': data.get('benefit_assessment'),
            'flags':              raw_flags,
        }

    segments = data.get('intervals', [])

    if segments:
        payload['time_series_block_s'] = block_s
        payload['time_series'] = [
            {
                't_s':              seg.get('elapsed_start_s'),
                'moving_time_s':    seg.get('moving_time_s'),
                'avg_power_w':      seg.get('avg_power_w'),
                'max_power_w':      seg.get('max_power_w'),
                'norm_power_w':     seg.get('norm_power_w'),
                'power_data_s':     seg.get('power_data_s'),
                'avg_hr_bpm':       seg.get('avg_hr_bpm'),
                'max_hr_bpm':       seg.get('max_hr_bpm'),
                'hr_data_s':        seg.get('hr_data_s'),
                'avg_cadence_rpm':  seg.get('avg_cadence_rpm'),
                'max_cadence_rpm':  seg.get('max_cadence_rpm'),
                'avg_speed_kph':    seg.get('avg_speed_kph'),
                'max_speed_kph':    seg.get('max_speed_kph'),
                'avg_gradient_pct': seg.get('avg_gradient_pct'),
                'max_gradient_pct': seg.get('max_gradient_pct'),
                'distance_km':      seg.get('distance_km'),
                'elevation_gain_m': seg.get('elevation_gain_m'),
            }
            for seg in segments
        ]

    if not data.get('sets'):
        whole_ride_metrics['pw_hr_decoupling_pct'] = _pw_hr_decoupling(segments)

    return payload
