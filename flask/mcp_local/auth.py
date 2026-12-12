"""Authenticate short-lived, isolated test tokens and bound local request work."""

from collections import defaultdict
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
import logging
from time import monotonic

import jwt
from mcp.server.transport_security import TransportSecurityMiddleware
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse, Response

logger = logging.getLogger(__name__)

ISSUER = "urn:veloclicks:local-test"
AUDIENCE = "urn:veloclicks:local-mcp"
READ_SCOPE = "activities:read"
MAX_REQUEST_BYTES = 16_384
account_id: ContextVar[int] = ContextVar("local_mcp_account_id")


def issue_test_token(key: str, user_id: int) -> str:
    """Mint a token for a fixture account using only the local signing key."""
    now = datetime.now(timezone.utc)
    if not 0 < user_id <= 2**31 - 1:
        raise ValueError("invalid_fixture_account")
    return jwt.encode({"sub": str(user_id), "iss": ISSUER, "aud": AUDIENCE,
                       "iat": now, "exp": now + timedelta(minutes=15),
                       "scope": READ_SCOPE}, key, algorithm="HS256")


class LocalAuth:
    """Apply per-account limits on a single-process, loopback test server."""

    def __init__(self, app, key: str, calls_per_minute: int, concurrent_calls: int, security):
        self.app = app
        self.security = TransportSecurityMiddleware(security)
        self.key = key
        self.calls_per_minute = calls_per_minute
        self.concurrent_calls = concurrent_calls
        self.window = 0
        self.counts = defaultdict(int)
        self.inflight = defaultdict(int)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] != "/mcp":
            await self.app(scope, receive, send)
            return

        rejected = await self.security.validate_request(HTTPConnection(scope))
        if rejected is not None:
            await rejected(scope, receive, send)
            return

        headers = [value for name, value in scope["headers"] if name.lower() == b"authorization"]
        try:
            if len(headers) != 1 or len(headers[0]) > 4096:
                raise ValueError
            scheme, token = headers[0].decode("ascii").split()
            if scheme.lower() != "bearer":
                raise ValueError
            claims = jwt.decode(token, self.key, algorithms=["HS256"], issuer=ISSUER, audience=AUDIENCE,
                                options={"require": ["exp", "iat", "sub", "aud", "iss"], "strict_aud": True})
            user_id = int(claims["sub"])
            if not 0 < user_id <= 2**31 - 1 or not 0 < claims["exp"] - claims["iat"] <= 900:
                raise ValueError
        except (jwt.InvalidTokenError, ValueError, TypeError):
            await JSONResponse({"error": "invalid_token"}, 401,
                               {"WWW-Authenticate": 'Bearer error="invalid_token"'})(scope, receive, send)
            return
        scopes = claims.get("scope")
        if not isinstance(scopes, str) or READ_SCOPE not in scopes.split():
            await JSONResponse({"error": "insufficient_scope"}, 403,
                               {"WWW-Authenticate": f'Bearer error="insufficient_scope", scope="{READ_SCOPE}"'})(scope, receive, send)
            return

        if scope["method"] != "POST":
            await Response(status_code=405, headers={"Allow": "POST"})(scope, receive, send)
            return

        minute = int(monotonic() // 60)
        if minute != self.window:
            self.window = minute
            self.counts.clear()
        if (self.counts.get(user_id, 0) >= self.calls_per_minute
                or self.inflight.get(user_id, 0) >= self.concurrent_calls
                or (user_id not in self.counts and len(self.counts) >= 1024)):
            logger.info("mcp_request status=rate_limited")
            await JSONResponse({"error": "rate_limited"}, 429, {"Retry-After": "60"})(scope, receive, send)
            return
        self.counts[user_id] += 1
        self.inflight[user_id] += 1
        context = account_id.set(user_id)
        try:
            body = bytearray()
            more = True
            while more:
                event = await receive()
                if event["type"] == "http.disconnect":
                    return
                chunk = event.get("body", b"")
                if len(body) + len(chunk) > MAX_REQUEST_BYTES:
                    await JSONResponse({"error": "request_too_large"}, 413)(scope, receive, send)
                    return
                body.extend(chunk)
                more = event.get("more_body", False)

            async def buffered_receive():
                """Replay the bounded body once, then forward disconnect events."""
                nonlocal body
                if body is None:
                    return await receive()
                message = {"type": "http.request", "body": bytes(body), "more_body": False}
                body = None
                return message

            async def uncached_send(message):
                """Keep authenticated tool responses out of HTTP caches."""
                if message["type"] == "http.response.start":
                    headers = [(name, value) for name, value in message.get("headers", [])
                               if name.lower() != b"cache-control"]
                    message = {**message, "headers": [*headers, (b"cache-control", b"no-store")]}
                await send(message)

            await self.app(scope, buffered_receive, uncached_send)
        finally:
            account_id.reset(context)
            self.inflight[user_id] -= 1
            if not self.inflight[user_id]:
                del self.inflight[user_id]
