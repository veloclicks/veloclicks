"""Exercise the local protocol and stored reads with no Flask or provider clients."""

from datetime import datetime, timedelta, timezone
import importlib.util
import json

import jwt
import pytest
from sqlalchemy import create_engine
from starlette.testclient import TestClient

from mcp_local.auth import AUDIENCE, ISSUER, issue_test_token
from mcp_local.server import create_app
from shared_activities.schema import activities, users
from shared_activities.training_reads import ActivityFilters, ReadError, TrainingReads, analytics

KEY = "local-fixture-key-" * 2
VERSION = "2025-11-25"


@pytest.fixture
def store(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'fixture.db'}")
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    recent, old = now - timedelta(days=30), now - timedelta(days=400)
    measured = {
        "power_source": "measured",
        "classification": {"workout_type": "threshold", "classification_method": "power_interval"},
        "evidence_detail": {"summary": {"interval_count": 3, "avg_interval_duration_s": 719,
                                        "avg_interval_power_w": 200, "cadence_decay_rpm": -7},
                            "sets": [{"intervals": [{"rep_number": 1, "avg_power_w": 200,
                                                     "avg_hr_bpm": 138, "snapshots": ["SECRET"]}]}]},
    }
    execution = {"data": {"coverage": {"hr": {"covered_s": 3400}, "power": {"covered_s": 3500}},
                           "execution_summary": {"recovery_hr_window_s": 5, "recoveries": [
                               {"after_rep": 1, "hr_drop_bpm": 26, "duration_s": 240}]},
                           "intervals": ["SECRET"]}}
    with engine.begin() as db:
        for table in (users, activities, analytics):
            table.create(db)
        for user, tier in ((1, "FREE_TIER"), (2, "PREMIUM_TIER")):
            db.execute(users.insert(), {"id": user, "membership_type": tier, "ftp": 260,
                                        "max_heart_rate": 185})
        for ride, owner, date in ((10, 1, recent), (11, 1, recent), (9, 1, old),
                                  (20, 2, recent), (21, 2, old)):
            db.execute(activities.insert(), {"id": ride, "user_id": owner, "start_date": date,
                                             "type": "VirtualRide", "name": f"Ride {ride}",
                                             "elapsed_time": 3600, "moving_time": 3600, "ftp": 220,
                                             "average_watts": 170, "weighted_average_watts": 176})
        for ride, owner, identity, data in (
            (10, 1, measured, execution),
            (11, 1, {"power_source": "estimated", "classification": {"workout_type": "endurance"}}, {}),
            (20, 1, measured, execution),  # Cross-owner analytics must not join.
            (21, 2, {"classification": {"workout_type": "threshold"}}, {}),
        ):
            db.execute(analytics.insert(), {"activity_id": ride, "user_id": owner,
                                            "classification_data": json.dumps(identity),
                                            "execution_data": json.dumps(data)})
    yield engine, (now.date() - timedelta(days=500)).isoformat(), now.date().isoformat()
    engine.dispose()


def _client(engine, **kwargs):
    return TestClient(create_app(engine, KEY, **kwargs), base_url="http://localhost",
                      headers={"Authorization": f"Bearer {issue_test_token(KEY, 1)}",
                               "Accept": "application/json, text/event-stream"})


def _rpc(client, method, params=None, identifier=1, **kwargs):
    body = {"jsonrpc": "2.0", "method": method}
    if identifier is not None:
        body["id"] = identifier
    if params is not None:
        body["params"] = params
    return client.post("/mcp", json=body, **kwargs)


def test_import_and_reads_without_flask(store):
    flask = importlib.util.find_spec("flask")
    assert flask is None or flask.origin is None, "Run in the documented isolated MCP environment"
    engine, start, end = store
    with engine.connect() as db:
        basic, premium = TrainingReads(db, 1, KEY), TrainingReads(db, 2, KEY)
        assert basic.profile()["current_ftp_w"] == 260
        assert premium.get(21)["analytics_status"] == "stale"
        assert premium.get(21)["workout_type"] == "unknown"
        assert premium.get(20)["analytics_status"] == "missing"
        for ride in (9, 20, 21):
            with pytest.raises(ReadError, match="activity_not_found"):
                basic.get(ride)
        page = basic.search(start, end, ActivityFilters(), limit=1)
        estimated = page["activities"][0]
        assert estimated["activity_id"] == "11"
        assert estimated["estimated_average_power_w"] == 170
        assert estimated["normalized_power_w"] is estimated["intensity_factor"] is estimated["power_tss"] is None
        cursor = page["next_cursor"]
        assert basic.search(start, end, ActivityFilters(), cursor=cursor)["activities"][0]["activity_id"] == "10"
        for candidate, filters, key in ((premium, ActivityFilters(), cursor),
                                        (basic, ActivityFilters(activity_type="Ride"), cursor),
                                        (basic, ActivityFilters(), "malformed")):
            with pytest.raises(ReadError, match="invalid_activity_cursor"):
                candidate.search(start, end, filters, cursor=key)
        result = basic.search(start, end, ActivityFilters("VirtualRide", "threshold", 3500, 3, 719, 200))
        assert [ride["activity_id"] for ride in result["activities"]] == ["10"]
        assert basic.search(start, end, ActivityFilters(min_interval_power_w=201))["activities"] == []
        assert premium.search(start, end, ActivityFilters())["activities"][1]["activity_id"] == "21"
        detail = basic.get(10, detail=True)
        assert detail["activity_ftp_w"] == 220
        assert detail["intensity_factor"] == 0.8
        assert detail["power_tss"] == 64
        assert detail["detail"]["recoveries"][0]["hr_drop_bpm"] == 26
        assert "SECRET" not in json.dumps(detail)
        summary = basic.summary(start, end)
        assert summary["activity_count"] == 2
        assert summary["workout_type_counts"] == {"endurance": 1, "threshold": 1}
        assert summary["totals"]["elapsed_s"] == 7200
        assert summary["totals"]["power_tss"] == 64
        assert summary["coverage_elapsed_s"] == {"hr": 3600, "power": 3600}
        assert summary["observed_activity_counts"]["power_tss"] == 1


def test_initialize_list_call_transport_and_errors(store, caplog):
    engine, start, end = store
    with _client(engine) as client:
        init = _rpc(client, "initialize", {"protocolVersion": VERSION, "capabilities": {},
                                           "clientInfo": {"name": "transport-fixture", "version": "1"}})
        assert init.status_code == 200 and init.json()["result"]["protocolVersion"] == VERSION
        assert "mcp-session-id" not in init.headers
        client.headers["MCP-Protocol-Version"] = VERSION
        notification = _rpc(client, "notifications/initialized", identifier=None)
        assert notification.status_code == 202 and notification.content == b""
        listed = _rpc(client, "tools/list").json()["result"]["tools"]
        assert {item["name"] for item in listed} == {
            "get_athlete_profile", "get_activity", "search_activities", "get_training_summary"
        }
        assert all(item["annotations"]["readOnlyHint"] for item in listed)
        out = _rpc(client, "tools/call", {"name": "get_activity", "arguments": {"activity_id": "10", "detail": True}})
        assert out.status_code == 200 and out.headers["Cache-Control"] == "no-store"
        result = out.json()["result"]
        assert not result["isError"] and result["structuredContent"]["activity_id"] == "10", result
        assert "SECRET" not in out.text and len(out.content) < 64_000
        search = _rpc(client, "tools/call", {"name": "search_activities", "arguments": {"date_from": start, "date_to": end}})
        assert len(search.json()["result"]["structuredContent"]["activities"]) == 2
        denied = _rpc(client, "tools/call", {"name": "get_activity", "arguments": {"activity_id": "20"}})
        assert "activity_not_found" in denied.text
        assert client.get("/mcp").status_code == 405
        assert client.get("/mcp", headers={"Origin": "https://untrusted.test"}).status_code == 403
        assert _rpc(client, "tools/list", headers={"Origin": "https://untrusted.test"}).status_code == 403
        assert client.post("/mcp", content=b"x" * 16385).status_code == 413
    assert issue_test_token(KEY, 1) not in caplog.text


@pytest.mark.parametrize("override,status", [
    ({"aud": "wrong"}, 401), ({"iss": "wrong"}, 401), ({"exp": 1}, 401), ({"scope": "other"}, 403),
])
def test_token_claims(store, override, status):
    engine, _, _ = store
    now = int(datetime.now(timezone.utc).timestamp())
    claims = {"iat": now, "exp": now + 30, "iss": ISSUER, "aud": AUDIENCE, "sub": "1",
              "scope": "activities:read"}
    token = jwt.encode({**claims, **override}, KEY, algorithm="HS256")
    with _client(engine) as client:
        response = _rpc(client, "tools/list", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == status
        assert token not in response.text


def test_missing_invalid_and_rate_limited(store):
    engine, _, _ = store
    with _client(engine, calls_per_minute=1) as client:
        assert _rpc(client, "tools/list", headers={"Authorization": ""}).status_code == 401
        assert _rpc(client, "tools/list", headers={"Authorization": "Bearer invalid"}).status_code == 401
        assert _rpc(client, "tools/list").status_code == 200
        limited = _rpc(client, "tools/list")
        assert limited.status_code == 429 and limited.headers["Retry-After"] == "60"
        assert _rpc(client, "tools/list", headers={
            "Authorization": f"Bearer {issue_test_token(KEY, 2)}"
        }).status_code == 200


def test_sparse_filtered_pages_continue_and_windows_exclude_upper_bound(store):
    engine, start, end = store
    with engine.begin() as db:
        start_date = datetime.fromisoformat(end) - timedelta(days=1)
        db.execute(activities.insert(), [
            {"id": identifier, "user_id": 1, "start_date": start_date}
            for identifier in range(100, 205)
        ])
        db.execute(activities.insert(), {"id": 999, "user_id": 1, "start_date": datetime.fromisoformat(end)})
    with engine.connect() as db:
        reads = TrainingReads(db, 1, KEY)
        filters = ActivityFilters(workout_type="threshold")
        first = reads.search(start, end, filters)
        assert first["activities"] == [] and first["next_cursor"]
        second = reads.search(start, end, filters, cursor=first["next_cursor"])
        assert [ride["activity_id"] for ride in second["activities"]] == ["10"]
        assert second["next_cursor"] is None
        assert reads.summary(start, end)["activity_count"] == 107
        with pytest.raises(ReadError, match="invalid_date_window"):
            reads.summary("2000-01-01", end)


def test_oversized_or_invalid_evidence_is_stale(store):
    engine, _, _ = store
    with engine.begin() as db:
        db.execute(analytics.update().where(analytics.c.activity_id == 10).values(
            classification_data=" " * 256_001, execution_data="{invalid json",
        ))
    with engine.connect() as db:
        ride = TrainingReads(db, 1, KEY).get(10, detail=True)
        assert ride["analytics_status"] == ride["execution_status"] == "stale"
        assert ride["detail"]["intervals"] == []
        assert ride["normalized_power_w"] is None
