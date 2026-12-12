"""Authorize activity coaching and coordinate analytics, generation and persistence."""

from collections.abc import Callable
import json

from app.analytics import activity_analyser
from app.models.ai_coach import ActivityInsight
from app.models.analytics import ActivityAnalytics
from app.models.db import db
from app.models.strava import Activity
from app.models.user import MembershipType, User


PAYLOAD_VERSION = 3  # Reconciled coverage, power provenance and observed execution.


class CoachingError(Exception):
    """A coaching failure with the status used by the existing HTTP API."""

    def __init__(self, message: str | None, status: int):
        super().__init__(message)
        self.message = message
        self.status = status


def _authorize_activity(user_id: int, activity_id: int) -> None:
    """Require a premium account and an activity owned by that account."""
    user = db.session.get(User, user_id)
    if not user:
        raise CoachingError("User not found", 404)
    if user.membership_type != MembershipType.PREMIUM_TIER:
        raise CoachingError("Premium membership required", 403)
    if not Activity.query.filter_by(id=activity_id, user_id=user_id).first():
        raise CoachingError("Activity not found", 404)


def _activity_payload(user_id: int, activity_id: int, *, refresh: bool = False) -> dict:
    """Save a prepared payload before any provider call, and reuse it on retry."""
    query = ActivityAnalytics.query.filter_by(activity_id=activity_id, user_id=user_id)
    analytics = query.first()
    previous = analytics.coaching_payload if analytics else None
    if not refresh and previous:
        cached = json.loads(previous)
        if cached.get('version') == PAYLOAD_VERSION:
            return cached['payload']

    result = activity_analyser.analyse_activity(user_id, activity_id, mode="llm")
    if not result["success"]:
        raise CoachingError(result["error"], 500)
    payload = result.get("llm_payload")
    if not payload:
        raise CoachingError("Failed to assemble activity data", 500)
    # Analysis commits its intermediate results to the shared analytics row.
    save_query = query if refresh else query.filter(ActivityAnalytics.coaching_payload == previous)
    prepared = json.dumps({'version': PAYLOAD_VERSION, 'payload': payload})
    saved = save_query.update({ActivityAnalytics.coaching_payload: prepared})
    if not saved and not refresh:
        current = query.populate_existing().one().coaching_payload
        if current is None:
            db.session.rollback()
            raise CoachingError("Activity analytics changed. Retry coaching.", 409)
        payload = json.loads(current)['payload']
    db.session.commit()
    return payload


def activity_summary(user_id: int, activity_id: int, *, refresh: bool = False) -> dict:
    """Return the coaching summary for an activity the account may access."""
    _authorize_activity(user_id, activity_id)
    return _activity_payload(user_id, activity_id, refresh=refresh)


def activity_coaching(user_id: int, activity_id: int,
                      generate: Callable[[dict], dict], regenerate: bool = False) -> dict:
    """Read or regenerate the authorized activity coaching report."""
    _authorize_activity(user_id, activity_id)
    return generate_activity_insight(user_id, activity_id, generate, regenerate=regenerate)


def _saved_insight(user_id: int, activity_id: int) -> ActivityInsight | None:
    return ActivityInsight.query.filter_by(
        activity_id=activity_id, user_id=user_id, insight_type="ACTIVITY_INSIGHT",
    ).first()


def _feedback(insight: ActivityInsight) -> dict | str | None:
    try:
        return json.loads(insight.coach_insight)
    except (ValueError, TypeError):
        return insight.coach_insight


def saved_activity_coaching(user_id: int, activity_id: int) -> dict:
    """Read saved feedback without running ride analytics or Coach."""
    _authorize_activity(user_id, activity_id)
    insight = _saved_insight(user_id, activity_id)
    return {"coaching": _feedback(insight) if insight else None}


def generate_activity_insight(user_id: int, activity_id: int,
                              generate: Callable[[dict], dict], regenerate: bool = False) -> dict:
    """Read or generate an insight for an authorized API request or an admin command."""
    insight = _saved_insight(user_id, activity_id)
    saved = _feedback(insight) if insight else None
    if saved and not regenerate:
        return {"coaching": saved}

    payload = _activity_payload(user_id, activity_id)
    result = generate(payload)
    if not result.get("success"):
        raise CoachingError(result.get("error"), 500)

    # A manual analytics refresh may finish while the provider is generating feedback.
    # Lock the same analytics row before writing so a stale insight cannot reappear.
    current = (ActivityAnalytics.query.filter_by(activity_id=activity_id, user_id=user_id)
               .with_for_update().populate_existing().first())
    cached = json.loads(current.coaching_payload) if current and current.coaching_payload else {}
    if cached.get('version') != PAYLOAD_VERSION or cached.get('payload') != payload:
        db.session.rollback()
        raise CoachingError("Activity analytics changed. Retry coaching.", 409)
    insight = _saved_insight(user_id, activity_id)
    if insight:
        insight.coach_insight = json.dumps(result["coaching"])
    else:
        db.session.add(ActivityInsight(
            activity_id=activity_id, user_id=user_id,
            insight_type="ACTIVITY_INSIGHT", coach_insight=json.dumps(result["coaching"]),
        ))
    db.session.commit()
    return {"coaching": result["coaching"], "token_usage": result.get("token_usage")}
