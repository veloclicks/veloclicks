"""Test signed requests without a real Gateway or AWS credentials."""

import io
from urllib.error import HTTPError

import boto3
import pytest
from botocore.credentials import Credentials

from delegated_api import DelegatedAPI
from shared_activities.delegation import MAX_DELEGATED_BYTES
from shared_activities.training_reads import ReadError

BASE = "https://fixture.execute-api.eu-west-2.amazonaws.com/delegated"
DIGEST = "a" * 64


@pytest.fixture
def client(monkeypatch):
    class FixtureSession:
        def get_credentials(self):
            return Credentials("fixture", "fixture-secret", "fixture-session")

    monkeypatch.setattr(boto3, "Session", FixtureSession)
    return DelegatedAPI(BASE, "eu-west-2")


def test_stream_calls_are_endpoint_bound_and_sigv4_signed(client, monkeypatch):
    def open_request(request, *, timeout):
        assert request.full_url == BASE + (
            "/strava/mcp-delegated/activity/21/streams?start_s=0&end_s=30&types=time%2Cwatts&aggregation_s=5"
        )
        assert request.method == "GET"
        headers = {key.lower(): value for key, value in request.header_items()}
        assert headers["x-veloclicks-grant"] == DIGEST
        assert headers["authorization"].startswith("AWS4-HMAC-SHA256")
        assert "x-veloclicks-grant" in headers["authorization"].split("Signature=")[0]
        assert headers["x-amz-security-token"] == "fixture-session"
        assert timeout == 7
        return io.BytesIO(b'{"points":[]}')

    monkeypatch.setattr(client.opener, "open", open_request)
    assert client.streams(DIGEST, 21, 0, 30, ["time", "watts"], 5) == {"points": []}
    with pytest.raises(ValueError, match="invalid_delegated_api_url"):
        DelegatedAPI("https://fixture.execute-api.eu-west-2.amazonaws.com.evil.test/delegated", "eu-west-2")


def test_bounded_responses_and_gateway_errors(client, monkeypatch):
    monkeypatch.setattr(client.opener, "open", lambda *args, **kwargs: io.BytesIO(b" " * (MAX_DELEGATED_BYTES + 1)))
    with pytest.raises(ReadError, match="response_too_large_reduce_window"):
        client.streams(DIGEST, 21, 0, 30, ["time"], 5)

    def reject(request, *, timeout):
        raise HTTPError(request.full_url, 429, "", {}, io.BytesIO(b'{"error":"secret upstream text"}'))

    monkeypatch.setattr(client.opener, "open", reject)
    with pytest.raises(ReadError, match="^rate_limited$"):
        client.streams(DIGEST, 21, 0, 30, ["time"], 5)


def test_sync_methods_carry_only_the_grant(client, monkeypatch):
    calls = []

    def open_request(request, *, timeout):
        calls.append((request.get_method(), request.full_url.removeprefix(BASE), request.data))
        assert request.get_header("X-veloclicks-grant") == DIGEST
        return io.BytesIO(b'{"revision":1}')

    monkeypatch.setattr(client.opener, "open", open_request)
    assert client.sync(DIGEST) == {"revision": 1}
    assert client.sync_status(DIGEST) == {"revision": 1}
    assert calls == [
        ("POST", "/strava/mcp-delegated/sync", b""),
        ("GET", "/strava/mcp-delegated/sync/status", None),
    ]
