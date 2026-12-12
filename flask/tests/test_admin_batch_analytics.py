"""Verify deterministic repair commands with stored rides and synthetic provider evidence."""

from datetime import datetime

import pytest

from app import create_app
from app.analytics import activity_analyser
from app.config import Config
from app.models import Activity, User, db
from app.models.ai_coach import ActivityInsight
from app.models.analytics import ActivityAnalytics
from app.models.user import MembershipType
from app.strava import strava_client, utils

BASE = ["admin", "analyse-activity", "--user-id", "1"]
WINDOW = ["--from", "2026-09-12", "--to", "2026-12-13", "--activity-type", "VirtualRide", "--limit", "20"]
STREAMS = {"time": {"data": [0, 1, 2, 3]}, "heartrate": {"data": [135, 136, 137, 138]}}


@pytest.fixture()
def app(monkeypatch):
    monkeypatch.setattr(Config, "SQLALCHEMY_DATABASE_URI", "sqlite://")
    app = create_app()
    with app.app_context():
        db.create_all()
        for user_id in (1, 2):
            db.session.add(User(id=user_id, email=f"rider{user_id}@example.test", username=f"rider{user_id}",
                                ftp=200, membership_type=MembershipType.PREMIUM_TIER))
        rides = [
            (1, 1, "2026-09-12", "VirtualRide"), (2, 1, "2026-12-12", "VirtualRide"),
            (3, 1, "2026-12-12", "VirtualRide"), (4, 1, "2026-12-13", "VirtualRide"),
            (5, 2, "2026-12-12", "VirtualRide"), (6, 1, "2026-11-01", "Ride"),
        ]
        for ride, owner, date, kind in rides:
            db.session.add(Activity(id=ride, user_id=owner, start_date=datetime.fromisoformat(date),
                                    elapsed_time=3, type=kind))
        db.session.add(ActivityAnalytics(activity_id=3, user_id=1,
                                        classification_data='{"power_source":"unavailable"}',
                                        execution_data='{"data":{"coverage":{"hr":{"covered_s":1},"power":{"covered_s":0}}}}',
                                        coaching_payload='{"version":3,"payload":{"prior":true}}'))
        db.session.add(ActivityInsight(activity_id=3, user_id=1, coach_insight='{"prior":true}'))
        db.session.commit()
        monkeypatch.setattr(utils, "get_access_token", lambda *_args, **_kwargs: "fixture")
        monkeypatch.setattr(strava_client, "fetch_power_metadata", lambda *_: {"device_watts": False})
        monkeypatch.setattr(strava_client, "fetch_streams", lambda *_args, **_kwargs: STREAMS)
        monkeypatch.setattr("app.admin.cli.get_coaching", lambda *_: pytest.fail("Batch must not invoke Coach"))
        yield app


def test_range_preview_default_force_and_skip_existing(app):
    cli = app.test_cli_runner()
    dry = cli.invoke(args=BASE + WINDOW + ["--dry-run"])
    assert dry.exit_code == 0 and "mode=full): 3, 2, 1" in dry.output
    assert ActivityAnalytics.query.count() == 1
    run = cli.invoke(args=BASE + WINDOW)
    assert run.exit_code == 0, run.output
    assert "3 succeeded, 0 failed, 0 unprocessed" in run.output
    assert {data.activity_id for data in ActivityAnalytics.query.all()} == {1, 2, 3}
    assert '"covered_s": 3' in ActivityAnalytics.query.filter_by(activity_id=3).one().execution_data
    assert ActivityAnalytics.query.filter_by(activity_id=3).one().coaching_payload is None
    assert ActivityInsight.query.count() == 0
    skip = cli.invoke(args=BASE + WINDOW + ["--skip-existing", "--dry-run"])
    assert "Selected 0 activities" in skip.output


def test_batch_halts_on_provider_throttle_without_losing_old_evidence(app, monkeypatch):
    def throttled(*_args, **_kwargs):
        raise strava_client.StravaFailure("rate_limit", 90)

    monkeypatch.setattr(strava_client, "fetch_streams", throttled)
    before = ActivityAnalytics.query.one().execution_data
    result = app.test_cli_runner().invoke(args=BASE + WINDOW)
    assert result.exit_code == 1
    assert "Retry after 90 seconds" in result.output and "0 succeeded, 1 failed, 2 unprocessed" in result.output
    assert ActivityAnalytics.query.one().execution_data == before
    assert ActivityInsight.query.count() == 1


def test_failed_refresh_preserves_cache_and_partial_row_can_retry(app, monkeypatch):
    cli = app.test_cli_runner()
    existing = ActivityAnalytics.query.one()
    existing.execution_data = None
    db.session.commit()
    preview = cli.invoke(args=BASE + WINDOW + ["--skip-existing", "--dry-run"])
    assert "3, 2, 1" in preview.output

    monkeypatch.setattr(strava_client, "fetch_streams", lambda *_args, **_kwargs: {})
    missing = cli.invoke(args=BASE + WINDOW + ["--skip-existing"])
    assert missing.exit_code == 1 and "streams_unavailable" in missing.output
    assert ActivityAnalytics.query.one().coaching_payload is not None

    monkeypatch.setattr(strava_client, "fetch_streams", lambda *_args, **_kwargs: STREAMS)
    with monkeypatch.context() as transient:
        def fail(*_):
            raise ValueError("metric fixture")
        transient.setattr(activity_analyser, "_ride_coverage", fail)
        failure = cli.invoke(args=BASE + WINDOW + ["--skip-existing"])
        assert failure.exit_code == 1 and "0 succeeded, 3 failed" in failure.output
        assert ActivityAnalytics.query.one().execution_data is None
        assert ActivityInsight.query.count() == 1

    assert cli.invoke(args=BASE + WINDOW + ["--skip-existing"]).exit_code == 0
    assert ActivityInsight.query.count() == 0


def test_positional_and_range_contracts(app):
    cli = app.test_cli_runner()
    run = cli.invoke(args=BASE + ["1", "5"])
    assert run.exit_code == 0 and "mode=structure" in run.output
    assert ActivityAnalytics.query.filter_by(activity_id=1).one().execution_data is None
    assert ActivityAnalytics.query.filter_by(activity_id=5).count() == 0
    full = cli.invoke(args=BASE + ["--mode", "full", "1"])
    assert full.exit_code == 0 and "mode=full" in full.output and '"data"' in full.output
    assert ActivityAnalytics.query.filter_by(activity_id=1).one().execution_data is not None
    assert cli.invoke(args=BASE + WINDOW + ["1"]).exit_code == 2
    assert cli.invoke(args=BASE + WINDOW + ["--mode", "llm"]).exit_code == 2


def test_inflight_coaching_cannot_recreate_a_cache_invalidated_by_refresh(app):
    from app.ai_coach.service import CoachingError, generate_activity_insight

    def provider(_payload):
        result = activity_analyser.analyse_activity(1, 3, mode="full", recalculate=True)
        assert result["success"]
        return {"success": True, "coaching": {"stale": True}}

    with pytest.raises(CoachingError, match="Activity analytics changed"):
        generate_activity_insight(1, 3, provider, regenerate=True)
    assert ActivityInsight.query.count() == 0
    assert ActivityAnalytics.query.one().coaching_payload is None
