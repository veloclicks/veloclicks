"""Exercise Authlib and the MCP gateway against an isolated PostgreSQL database."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from unittest.mock import Mock
import json
import os
import re
import sys

import psycopg2
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from authlib.oauth2.rfc7636 import create_s256_code_challenge
from psycopg2.extras import RealDictCursor
from sqlalchemy import create_engine

from oauth_app import Client, create_oauth_app
from oauth_store import digest

ISSUER = "https://oauth.veloclicks.com"
RESOURCE = "https://mcp.veloclicks.com/mcp"
REDIRECT = "https://chatgpt.com/connector-fixture/callback"
SECRET = "fixture-client-secret"
VERIFIER = "R" * 43
KEY = "fixture-key-" * 4
ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture()
def store():
    """Apply the real migration beside a minimal existing account in disposable PostgreSQL."""
    from psycopg2.extensions import parse_dsn
    from sqlalchemy.engine import URL

    dsn = os.environ.get("OAUTH_TEST_DSN")
    if not dsn:
        pytest.skip("OAUTH_TEST_DSN must point at a disposable empty PostgreSQL database")
    config = parse_dsn(dsn)
    if config.get("dbname") != "veloclicks_oauth_test" or not config.get("host", "").startswith("/"):
        pytest.fail("Use a local Unix socket and a dedicated veloclicks_oauth_test database")
    url = URL.create("postgresql+psycopg2", database=config["dbname"],
                     query={k: v for k, v in config.items() if k != "dbname"})
    engine = create_engine(url)
    spec = spec_from_file_location("oauth_migration", ROOT / "flask/app/migrations/versions/b15a7c9dd201_oauth_grants.py")
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)

    @contextmanager
    def transaction():
        with closing(psycopg2.connect(dsn, cursor_factory=RealDictCursor)) as db, db:
            yield db

    with engine.begin() as db:
        db.exec_driver_sql("""CREATE TABLE vc_user (id integer primary key, ftp integer,
                           membership_type text, max_heart_rate integer, resting_heart_rate integer)""")
        db.exec_driver_sql("INSERT INTO vc_user VALUES (7, 220, 'PREMIUM_TIER', 185, 55)")
        with Operations.context(MigrationContext.configure(db)):
            migration.upgrade()
        db.exec_driver_sql("GRANT EXECUTE ON FUNCTION vc_mcp_admit(integer, integer) TO CURRENT_USER")
    try:
        yield transaction, engine
    finally:
        with engine.begin() as db:
            with Operations.context(MigrationContext.configure(db)):
                migration.downgrade()
            db.exec_driver_sql("DROP TABLE vc_user")
        engine.dispose()


@pytest.fixture()
def application(store):
    transaction, _ = store
    return create_oauth_app(issuer=ISSUER, resource=RESOURCE, client=Client("fixture", REDIRECT, digest(SECRET)),
                            cookie_key=KEY, transaction=transaction,
                            authenticate=lambda user, password: SimpleNamespace(id=7)
                            if (user, password) == ("rider", "password") else None)


def auth_query(**overrides):
    return dict(client_id="fixture", redirect_uri=REDIRECT, response_type="code", scope="activities:read",
                resource=RESOURCE, state="test-state", code_challenge=create_s256_code_challenge(VERIFIER),
                code_challenge_method="S256") | overrides


def authorize(application):
    with application.test_client() as browser:
        response = browser.get("/oauth/authorize", base_url=ISSUER, query_string=auth_query())
        assert response.status_code == 200, response.get_data(as_text=True)
        assert "Secure; HttpOnly;" in response.headers["Set-Cookie"]
        csrf = re.search(r'name="csrf" value="([^"]+)"', response.get_data(as_text=True))[1]
        response = browser.post("/oauth/authorize", base_url=ISSUER, query_string=auth_query(),
                                data={"identifier": "rider", "password": "password", "decision": "allow", "csrf": csrf})
        assert response.status_code == 302, response.get_data(as_text=True)
        values = parse_qs(urlsplit(response.location).query)
        assert values["state"] == ["test-state"]
        return values["code"][0]


def token_request(application, **overrides):
    args = dict(grant_type="authorization_code", redirect_uri=REDIRECT, resource=RESOURCE, code_verifier=VERIFIER)
    return application.test_client().post("/oauth/token", base_url=ISSUER, auth=("fixture", SECRET),
                                          data=args | overrides)


def refresh(application, value):
    return application.test_client().post("/oauth/token", base_url=ISSUER, auth=("fixture", SECRET),
                                          data={"grant_type": "refresh_token", "refresh_token": value})


def test_pkce_code_and_refresh_rotation(application, store):
    code = authorize(application)
    assert token_request(application, code=code, code_verifier="").status_code == 400
    assert token_request(application, code=code, code_verifier="X" * 43).status_code == 400
    assert token_request(application, code=code, resource="https://other.example/mcp").json["error"] == "invalid_target"
    assert token_request(application, code=code, redirect_uri="https://other.example/callback").status_code == 400
    issued = token_request(application, code=code)
    assert issued.status_code == 200, issued.get_data(as_text=True)
    tokens = issued.json
    assert token_request(application, code=code).json["error"] == "invalid_grant"
    assert issued.headers["Cache-Control"] == "no-store"
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: refresh(application, tokens["refresh_token"]), range(2)))
    assert sorted(response.status_code for response in results) == [200, 400]
    rotated = next(response.json for response in results if response.status_code == 200)
    assert rotated["refresh_token"] != tokens["refresh_token"]
    assert refresh(application, rotated["refresh_token"]).json["error"] == "invalid_grant"
    _, engine = store
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT count(*) FROM vc_mcp_active_access").scalar() == 0


@pytest.mark.parametrize("override", [
    {"code_challenge_method": "plain"}, {"code_challenge": ""},
    {"redirect_uri": "https://chatgpt.com.evil.test/callback"}, {"scope": "activities:sync"},
])
def test_invalid_browser_grants_stay_on_issuer(application, override):
    response = application.test_client().get("/oauth/authorize", base_url=ISSUER, query_string=auth_query(**override))
    assert response.status_code == 400 and "Location" not in response.headers


def test_consent_and_revocation(application):
    with application.test_client() as browser:
        metadata = browser.get("/.well-known/oauth-authorization-server", base_url=ISSUER).json
        assert metadata["code_challenge_methods_supported"] == ["S256"]
        assert browser.post("/oauth/authorize", base_url=ISSUER, query_string=auth_query(),
                            data={"decision": "allow", "csrf": "unbound"}).status_code == 400
    tokens = token_request(application, code=authorize(application)).json
    with application.test_client() as browser:
        assert browser.post("/oauth/revoke", base_url=ISSUER,
                            data={"token": tokens["access_token"]}).status_code == 401
        assert browser.post("/oauth/revoke", base_url=ISSUER, auth=("fixture", SECRET),
                            data={"token": tokens["access_token"]}).status_code == 200
    assert refresh(application, tokens["refresh_token"]).json["error"] == "invalid_grant"


def test_remote_gateway_only_releases_data_after_authorization(application, store, monkeypatch):
    spec = spec_from_file_location("mcp_gateway_fixture", ROOT / "aws/lambdas/mcp/handler.py")
    remote = module_from_spec(spec)
    spec.loader.exec_module(remote)
    _, engine = store
    monkeypatch.setenv("MCP_CONFIG_PARAMETER", "/fixture")
    config = {"client_id": "fixture", "cursor_key": KEY, "calls_per_minute": 1}
    monkeypatch.setattr(remote, "configuration", lambda _: (engine, config))
    monkeypatch.delenv("MCP_DELEGATED_API_URL", raising=False)
    headers = {"host": remote.HOST, "content-type": "application/json",
               "accept": "application/json, text/event-stream", "mcp-protocol-version": "2025-11-25"}

    def invoke(method, params=None, token=None, *, path="/mcp", verb="POST"):
        event = {
            "version": "2.0", "rawPath": path, "rawQueryString": "",
            "headers": {**headers, **({"authorization": f"Bearer {token}"} if token else {})},
            "requestContext": {"domainName": remote.HOST, "http": {
                "method": verb, "path": path, "sourceIp": "127.0.0.1",
            }},
            "body": json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}),
        }
        return remote.handler(event, SimpleNamespace())

    discovery = invoke("", path=remote.METADATA_PATH, verb="GET")
    assert json.loads(discovery["body"])["resource"] == RESOURCE
    initialized = invoke("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                        "clientInfo": {"name": "fixture", "version": "1"}})
    assert initialized["statusCode"] == 200
    listed = json.loads(invoke("tools/list")["body"])["result"]["tools"]
    assert len(listed) == 4
    params = {"name": "get_athlete_profile", "arguments": {}}
    before = json.loads(invoke("tools/call", params)["body"])["result"]
    assert before["isError"] and "mcp/www_authenticate" in before["_meta"]
    access = token_request(application, code=authorize(application)).json["access_token"]
    for change, restore, error in (
        ("UPDATE vc_oauth_grant SET resource='https://wrong.test/mcp'",
         "UPDATE vc_oauth_grant SET resource='https://mcp.veloclicks.com/mcp'", "invalid_token"),
        ("UPDATE vc_oauth_token SET scope='other'",
         "UPDATE vc_oauth_token SET scope='activities:read'", "insufficient_scope"),
        ("UPDATE vc_oauth_token SET access_expires_at=now()-interval '1 second'",
         "UPDATE vc_oauth_token SET access_expires_at=now()+interval '5 minutes'", "invalid_token"),
    ):
        with engine.begin() as db:
            db.exec_driver_sql(change)
        denied = invoke("tools/call", params, access)
        assert error in denied["headers"]["www-authenticate"]
        assert json.loads(denied["body"])["result"]["isError"]
        with engine.begin() as db:
            db.exec_driver_sql(restore)
    after = json.loads(invoke("tools/call", params, access)["body"])["result"]
    assert after["structuredContent"]["current_ftp_w"] == 220
    assert invoke("tools/call", params, access)["statusCode"] == 429

    delegate = Mock()
    delegate.streams.return_value = {"points": [{"time": 0, "watts": 120}]}
    monkeypatch.setitem(sys.modules, "delegated_api",
                        SimpleNamespace(DelegatedAPI=lambda *_: delegate))
    monkeypatch.setenv("MCP_DELEGATED_API_URL", "https://fixture.test/delegated")
    monkeypatch.setenv("AWS_REGION", "eu-west-2")
    config["calls_per_minute"] = 5
    listed = json.loads(invoke("tools/list")["body"])["result"]["tools"]
    stream_tool = next(tool for tool in listed if tool["name"] == "get_activity_streams")
    assert set(stream_tool["inputSchema"]["properties"]["streams"]["anyOf"][0]["items"]["enum"]) == {
        "time", "watts", "heartrate", "cadence", "grade_smooth", "altitude", "distance",
    }
    requested = ["time", "watts", "heartrate", "cadence", "grade_smooth", "altitude", "distance"]
    streams = {"name": "get_activity_streams", "arguments": {
        "activity_id": "21", "start_s": 0, "end_s": 30, "streams": requested,
    }}
    before = json.loads(invoke("tools/call", streams)["body"])["result"]
    assert before["isError"]
    delegate.streams.assert_not_called()
    after = json.loads(invoke("tools/call", streams, access)["body"])["result"]
    assert after["structuredContent"] == delegate.streams.return_value
    delegate.streams.assert_called_once_with(digest(access), 21, 0, 30, requested, 30)

    tools = {tool["name"]: tool for tool in listed}
    assert tools["sync_activities"]["annotations"]["readOnlyHint"] is False
    assert tools["get_sync_status"]["annotations"]["readOnlyHint"] is True
    sync = {"name": "sync_activities", "arguments": {}}
    status = {"name": "get_sync_status", "arguments": {}}
    assert json.loads(invoke("tools/call", sync)["body"])["result"]["isError"]
    delegate.sync.assert_not_called()
    delegate.sync.return_value = {"queued": True, "outcome": "queued", "revision": 0}
    delegate.sync_status.return_value = {"status": "complete", "revision": 1}
    assert json.loads(invoke("tools/call", sync, access)["body"])["result"]["structuredContent"]["queued"]
    assert json.loads(invoke("tools/call", status, access)["body"])["result"]["structuredContent"]["revision"] == 1
    delegate.sync.assert_called_once_with(digest(access))
    delegate.sync_status.assert_called_once_with(digest(access))


def test_owner_can_disconnect_without_web_token(application):
    tokens = token_request(application, code=authorize(application)).json
    assert tokens["access_token"]
    with application.test_client() as browser:
        page = browser.get("/oauth/disconnect", base_url=ISSUER)
        csrf = re.search(r'name="csrf" value="([^"]+)"', page.get_data(as_text=True))[1]
        response = browser.post("/oauth/disconnect", base_url=ISSUER,
                                data={"csrf": csrf, "decision": "allow", "identifier": "rider", "password": "password"})
        assert response.status_code == 200
    assert refresh(application, tokens["refresh_token"]).json["error"] == "invalid_grant"


def test_rest_gateway_uses_v1_headers_and_preserves_legacy_routes(application, monkeypatch):
    from apig_wsgi import make_lambda_handler
    import oauth_gateway

    monkeypatch.setenv("OAUTH_CONFIG_PARAMETER", "/fixture")
    monkeypatch.setattr(oauth_gateway, "application", lambda *_: make_lambda_handler(application))
    event = {"resource": "/oauth/authorize", "path": "/oauth/authorize", "httpMethod": "GET",
             "multiValueQueryStringParameters": {key: [value] for key, value in auth_query().items()},
             "requestContext": {"domainName": "oauth.veloclicks.com", "identity": {"sourceIp": "127.0.0.1"}},
             "headers": {"Host": "ignored.invalid"}}
    response = oauth_gateway.handle(event, SimpleNamespace())
    assert response["statusCode"] == 200
    headers = {key.lower(): value for key, value in response["multiValueHeaders"].items()}
    assert "Secure" in headers["set-cookie"][0]
    assert headers["cache-control"] == ["no-store"]
    event["requestContext"]["domainName"] = "execute-api.invalid"
    assert oauth_gateway.handle(event, SimpleNamespace())["statusCode"] == 404


def test_concurrent_code_exchange_issues_one_grant(application, store):
    code = authorize(application)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: token_request(application, code=code), range(2)))
    assert sorted(response.status_code for response in results) == [200, 400]
    _, engine = store
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT count(*) FROM vc_oauth_grant").scalar() == 1
