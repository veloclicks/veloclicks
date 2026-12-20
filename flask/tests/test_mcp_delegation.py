"""Exercise the IAM-to-Flask boundary with fixture grants and a mocked provider."""

from datetime import datetime, timezone
from hashlib import sha256
from unittest.mock import Mock

import pytest
from sqlalchemy import text

from app import create_app
from app.config import Config
from app.models import Activity, User, db
from app.strava import service, strava_client

ROLE = "arn:aws:iam::123456789012:role/veloclicks/mcp"
PRINCIPAL = "arn:aws:sts::123456789012:assumed-role/mcp/lambda"
ISSUER = "https://oauth.example.test"
RESOURCE = "https://mcp.example.test/mcp"
DIGEST = sha256(b"fixture token").hexdigest()
STREAM = "/strava/mcp-delegated/activity/21/streams"


@pytest.fixture
def delegation(monkeypatch):
    monkeypatch.setattr(Config, "SQLALCHEMY_DATABASE_URI", "sqlite://")
    monkeypatch.setenv("MCP_DELEGATE_ROLE_ARN", ROLE)
    monkeypatch.setenv("MCP_OAUTH_ISSUER", ISSUER)
    monkeypatch.setenv("MCP_RESOURCE", RESOURCE)
    monkeypatch.setenv("MCP_OAUTH_CLIENT_ID", "test-client")
    application = create_app()
    with application.app_context():
        db.create_all()
        for owner in (1, 2):
            db.session.add(User(id=owner, username=f"rider{owner}", email=f"rider{owner}@example.test"))
        db.session.add_all(Activity(id=20 + owner, user_id=owner, start_date=datetime.now(timezone.utc))
                           for owner in (1, 2))
        db.session.execute(text("""
            CREATE TABLE vc_mcp_active_access (
                access_digest TEXT, issuer TEXT, resource TEXT, client_id TEXT, scope TEXT, account_id INTEGER
            )
        """))
        db.session.execute(text("""
            INSERT INTO vc_mcp_active_access VALUES (:digest, :issuer, :resource, 'test-client', 'activities:read', 1)
        """), {"digest": DIGEST, "issuer": ISSUER, "resource": RESOURCE})
        db.session.commit()
        yield application.test_client()


def call(client, path=STREAM, *, principal=PRINCIPAL, digest=DIGEST, query=None, method="GET"):
    return client.open(path, method=method, query_string=query,
                       headers={"X-Veloclicks-Grant": digest, "Remote-User": PRINCIPAL},
                       environ_overrides={"REMOTE_USER": principal})


@pytest.mark.parametrize("principal,digest,path,status", [
    ("", DIGEST, STREAM, 403),
    (PRINCIPAL.replace("123456789012", "123456789013"), DIGEST, STREAM, 403),
    (PRINCIPAL.replace("/mcp/", "/other/"), DIGEST, STREAM, 403),
    (PRINCIPAL, "a" * 64, STREAM, 401),
    (PRINCIPAL, DIGEST, STREAM.replace("/21/", "/22/"), 404),
])
def test_stream_access_precedes_provider(delegation, monkeypatch, principal, digest, path, status):
    fetch = Mock()
    monkeypatch.setattr(service, "get_activity_streams", fetch)
    response = call(delegation, path, principal=principal, digest=digest, query={"start_s": 0, "end_s": 30})
    assert response.status_code == status
    fetch.assert_not_called()


@pytest.mark.parametrize("field,value,status", [
    ("issuer", "other", 401), ("resource", "other", 401), ("client_id", "other", 401),
    ("scope", "profile:read", 403),
])
def test_grant_binding(delegation, field, value, status):
    db.session.execute(text(f"UPDATE vc_mcp_active_access SET {field} = :value"), {"value": value})
    db.session.commit()
    assert call(delegation, query={"start_s": 0, "end_s": 30}).status_code == status


def test_elapsed_aggregation_and_power_provenance(delegation, monkeypatch):
    fetch = Mock(return_value={"time": {"data": [0, 2, 6, 10, 11]},
                               "watts": {"data": [100, 200, None, 300, 900]},
                               "heartrate": {"data": [0, 150, 155, 160]}})
    monkeypatch.setattr(service, "get_activity_streams", fetch)
    monkeypatch.setattr(service, "get_power_source", lambda *args, **kwargs: "estimated")
    response = call(delegation, query={"start_s": 0, "end_s": 11, "aggregation_s": 5})
    assert response.status_code == 200
    data = response.json
    assert data["power_source"] == "estimated"
    assert data["units"]["watts"] == "W"
    assert data["coverage"]["watts"]["observed_samples"] == 3
    assert data["coverage"]["watts"]["covered_s"] < 11
    assert [point["watts"] for point in data["points"]] == [150, None, 300]
    assert [point["heartrate"] for point in data["points"]] == [150, 155, 160]
    fetch.assert_called_once_with(1, 21, ["time", "watts", "heartrate", "cadence"], strict=True)

    truncated = call(delegation, query={"start_s": 0, "end_s": 300, "aggregation_s": 1, "types": "time"})
    assert truncated.status_code == 200
    assert len(truncated.json["points"]) == 240
    assert truncated.json["next_start_s"] == 240
    assert truncated.json["truncated"] is True


def test_provider_errors_and_window_validation(delegation, monkeypatch):
    fetch = Mock(side_effect=strava_client.StravaFailure("rate_limit", 900))
    monkeypatch.setattr(service, "get_activity_streams", fetch)
    for query in ({"start_s": 30, "end_s": 30}, {"start_s": 0, "end_s": 30, "types": "latlng"},
                  [("start_s", 0), ("start_s", 1), ("end_s", 30)]):
        assert call(delegation, query=query).status_code == 400
    fetch.assert_not_called()
    assert call(delegation, query={"start_s": 0, "end_s": 30}).status_code == 429
    fetch.side_effect = strava_client.StravaFailure("reconnect")
    assert call(delegation, query={"start_s": 0, "end_s": 30}).status_code == 409
    fetch.side_effect = None
    fetch.return_value = {}
    assert call(delegation, query={"start_s": 0, "end_s": 30}).status_code == 404


def test_web_stream_contract(delegation, monkeypatch):
    from datetime import timedelta

    import jwt

    from flask import current_app

    streams = {"time": {"data": [0, 1]}, "watts": {"data": [100, 200]}}
    fetch = Mock(return_value=streams)
    monkeypatch.setattr(Config, "SECRET_KEY", "fixture-signing-key-with-sufficient-length")
    monkeypatch.setitem(current_app.config, "SECRET_KEY", Config.SECRET_KEY)
    monkeypatch.setattr(service, "get_activity_streams", fetch)
    token = jwt.encode({"user_id": 1, "type": "access",
                        "exp": datetime.now(timezone.utc) + timedelta(minutes=1)}, Config.SECRET_KEY, "HS256")
    response = delegation.get("/strava/activity/21/streams", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.json == streams
    fetch.assert_called_once()
    assert not fetch.call_args.kwargs


def test_stream_response_byte_cap(delegation, monkeypatch):
    from app.strava import routes

    monkeypatch.setattr(routes, "MAX_DELEGATED_BYTES", 50)
    monkeypatch.setattr(service, "get_activity_streams", lambda *args, **kwargs: {"time": {"data": [0, 1]}})
    response = call(delegation, query={"start_s": 0, "end_s": 30, "types": "time"})
    assert response.status_code == 422
    assert response.json["error"] == "response_too_large_reduce_window"


SYNC = "/strava/mcp-delegated/sync"
STATUS = SYNC + "/status"


def test_sync_reuses_manual_slot_and_imports_only_missing(delegation, monkeypatch):
    from datetime import timedelta

    from app.models import ActivityAnalytics, SyncHistory
    from app.models.activity_work import ActivitySyncJob
    from app.shared_activities.entitlement import activity_cutoff
    from app.strava import dispatch, synchronisation

    schedule = Mock()
    monkeypatch.setattr(dispatch, "schedule_account", schedule)

    now = datetime.now(timezone.utc).replace(microsecond=0)
    monkeypatch.setattr(synchronisation, "_now", lambda: now)
    user = db.session.get(User, 1)
    user.strava_access_token = "fixture-access"
    user.token_expiry_epoch = int((now + timedelta(hours=1)).timestamp())
    existing = db.session.get(Activity, 21)
    existing.name = "Stored ride"
    existing.start_date = (now - timedelta(days=1)).replace(tzinfo=None)
    db.session.add_all([
        ActivityAnalytics(activity_id=21, user_id=1, execution_data='{"stored": true}'),
        SyncHistory(user_id=1, from_date=activity_cutoff(user.membership_type.value, now), to_date=now),
    ])
    db.session.commit()

    assert call(delegation, STATUS).json["status"] == "idle"
    rejected = call(delegation, SYNC, method="POST", query={"user_id": 2})
    assert rejected.status_code == 400
    assert call(delegation, SYNC, method="POST", principal="").status_code == 403
    assert call(delegation, SYNC, method="POST", digest="b" * 64).status_code == 401
    assert db.session.get(ActivitySyncJob, 1) is None

    fetch = Mock(side_effect=[
        strava_client.StravaFailure("rate_limit", 90),
        [{"id": activity_id, "start_date": existing.start_date.isoformat(), "name": "Provider name"}
         for activity_id in [21, 22, 23, 23]],
    ])
    monkeypatch.setattr(strava_client, "fetch_activity_page", fetch)
    queued = call(delegation, SYNC, method="POST")
    assert queued.status_code == 202 and queued.json["queued"]
    assert queued.json["outcome"] == "queued"
    assert schedule.call_args.args[0] == 1
    assert call(delegation, SYNC, method="POST").json["outcome"] == "already_active"
    fetch.assert_not_called()
    assert db.session.get(ActivitySyncJob, 2) is None

    second_digest = "b" * 64
    db.session.execute(text("INSERT INTO vc_mcp_active_access VALUES (:digest, :issuer, :resource,"
                            " 'test-client', 'activities:read', 2)"),
                       {"digest": second_digest, "issuer": ISSUER, "resource": RESOURCE})
    db.session.commit()
    assert call(delegation, STATUS, digest=second_digest).json["status"] == "idle"
    disconnected = call(delegation, SYNC, method="POST", digest=second_digest)
    assert disconnected.json["outcome"] == "reconnect" and not disconnected.json["queued"]
    assert db.session.get(ActivitySyncJob, 2) is None

    assert synchronisation.process_one("fixture", "fixture")
    limited = call(delegation, SYNC, method="POST")
    assert limited.json["outcome"] == "rate_limited" and not limited.json["queued"]
    assert call(delegation, STATUS).json["error"] == "rate_limit"
    assert not synchronisation.process_one("fixture", "fixture")
    clock = now + timedelta(seconds=90)
    monkeypatch.setattr(synchronisation, "_now", lambda: clock)
    assert synchronisation.process_one("fixture", "fixture")
    complete = call(delegation, STATUS).json
    assert complete["status"] == "complete" and complete["revision"] == 1
    assert [(item.id, item.user_id) for item in Activity.query.order_by(Activity.id)] == [(21, 1), (22, 2), (23, 1)]
    assert db.session.get(Activity, 21).name == "Stored ride"
    assert ActivityAnalytics.query.one().execution_data == '{"stored": true}'


def test_terrain_observations_and_partial_buckets(delegation, monkeypatch):
    fetch = Mock(return_value={
        "time": {"data": [12, 9, 18, 14, 10, 13]},
        "grade_smooth": {"data": [-8, 99, -2, None, -4, 0]},
        "altitude": {"data": [104, 999, 120, 106, 100]},
        "distance": {"data": [505, 490, 560, None, 500, 515]},
    })
    monkeypatch.setattr(service, "get_activity_streams", fetch)
    power = Mock()
    monkeypatch.setattr(service, "get_power_source", power)
    params = {"start_s": 10, "end_s": 18, "types": "time,grade_smooth,altitude,distance"}
    response = call(delegation, query={**params, "aggregation_s": 5})
    assert response.status_code == 200
    assert response.json["units"] == {"time": "s", "grade_smooth": "%", "altitude": "m", "distance": "m"}
    assert response.json["points"] == [
        {"time": 10, "grade_smooth": -4, "altitude": 103.33, "distance": 515},
        {"time": 15, "grade_smooth": None, "altitude": None, "distance": None},
    ]
    assert all(signal["observed_samples"] == 3 for signal in response.json["coverage"].values())
    fetch.assert_called_once_with(1, 21, ["time", "grade_smooth", "altitude", "distance"], strict=True)
    power.assert_not_called()

    native = call(delegation, query={**params, "aggregation_s": 1}).json["points"]
    assert native[0] == {"time": 10, "grade_smooth": -4, "altitude": 100, "distance": 500}
    assert native[1] == {"time": 11, "grade_smooth": None, "altitude": None, "distance": None}
    assert native[3] == {"time": 13, "grade_smooth": 0, "altitude": None, "distance": 515}
    assert native[-1]["time"] == 17


def test_terrain_preserves_point_and_byte_caps(delegation, monkeypatch):
    from app.strava import routes

    monkeypatch.setattr(service, "get_activity_streams", lambda *args, **kwargs: {"time": {"data": [0, 2]}})
    params = {"start_s": 0, "end_s": 300, "types": "distance", "aggregation_s": 1}
    response = call(delegation, query=params)
    assert response.status_code == 200
    assert response.json["truncated"] and response.json["next_start_s"] == 240
    assert len(response.json["points"]) == 240
    assert response.json["points"][0] == {"time": 0, "distance": None}
    monkeypatch.setattr(routes, "MAX_DELEGATED_BYTES", 100)
    assert call(delegation, query={**params, "types": "grade_smooth,altitude,distance"}).status_code == 422
