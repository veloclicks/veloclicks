"""Stateless MCP adapter for API Gateway HTTP API payload format 2.0."""

from contextvars import ContextVar
from functools import lru_cache
from hashlib import sha256
import json
import logging
import os
from re import fullmatch
from time import perf_counter
from uuid import uuid4

import anyio
from mangum import Mangum
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent
from sqlalchemy import create_engine, text
from starlette.responses import JSONResponse, Response

from mcp_local.tools import register_stream_tool, register_sync_tools, register_tools, tool_result
from shared_activities.delegation import ACCESS_QUERY, READ_SCOPE
from shared_activities.training_reads import ReadError, TrainingReads

ISSUER = "https://oauth.veloclicks.com"
HOST = "mcp.veloclicks.com"
METADATA_PATH = "/.well-known/oauth-protected-resource/mcp"
TOKEN = ContextVar("mcp_bearer", default=None)
logger = logging.getLogger(__name__)

ADMIT_QUERY = text("SELECT vc_mcp_admit(:owner, :maximum)")


def _token(headers):
    """Extract a single opaque Bearer credential without allowing ambiguous headers."""
    values = [value for key, value in headers if key.lower() == b"authorization"]
    if len(values) != 1 or len(values[0]) > 256:
        return None
    try:
        scheme, token = values[0].decode("ascii").split()
    except (UnicodeError, ValueError):
        return None
    return token if scheme.lower() == "bearer" and fullmatch(r"[A-Za-z0-9._~-]{30,150}", token) else None


def _challenge(host, error, description):
    """Signal the documented ChatGPT linking flow without releasing private data."""
    header = (f'Bearer resource_metadata="https://{host}{METADATA_PATH}", scope="{READ_SCOPE}", '
              f'error="{error}", error_description="{description}"')
    return CallToolResult(content=[TextContent(type="text", text=description)], isError=True,
                          _meta={"mcp/www_authenticate": [header]})


def _error(message):
    """Return a fixed public error identifier."""
    return CallToolResult(content=[TextContent(type="text", text=message)], isError=True)


def create_app(engine, *, client_id, cursor_key, quota=60, issuer=ISSUER, host=HOST, delegated=None):
    """Configure stateless transport and resolve every protected tool's own identity."""
    if not client_id or len(cursor_key.encode()) < 32 or not 1 <= quota <= 600:
        raise ValueError("invalid_mcp_configuration")
    resource = f"https://{host}/mcp"
    server = FastMCP("Veloclicks training reads", stateless_http=True, json_response=True,
                     transport_security=TransportSecuritySettings(
                         enable_dns_rebinding_protection=True, allowed_hosts=[host], allowed_origins=[],
                     ))

    def execute(token, tool, args, kwargs):
        """Authorize, admit and read using explicit connection ownership."""
        started, request_id, status = perf_counter(), uuid4().hex, "ok"
        stage = "token_check"
        try:
            if token is None:
                status = "invalid_token"
                return _challenge(host, status, "Connect your Veloclicks account to continue.")
            stage = "connect"
            with engine.begin() as connection:
                stage = "statement_timeout"
                # Transaction-local settings also work through PostgreSQL poolers.
                connection.execute(text("SET LOCAL statement_timeout = '2500ms'"))
                stage = "access_lookup"
                digest = sha256(token.encode()).hexdigest()
                account = connection.execute(ACCESS_QUERY, {
                    "digest": digest, "issuer": issuer,
                    "resource": resource, "client_id": client_id,
                }).one_or_none()
                if not account:
                    status = "invalid_token"
                    return _challenge(host, status, "Reconnect your Veloclicks account.")
                if READ_SCOPE not in account.scope.split():
                    status = "insufficient_scope"
                    return _challenge(host, status, "Grant activity read access to continue.")
                # A transactional advisory lock limits concurrent reads to one per
                # account without a persistent lease surviving Lambda failure.
                stage = "advisory_lock"
                locked = connection.scalar(text("SELECT pg_try_advisory_xact_lock(41037, :owner)"),
                                           {"owner": account.account_id})
                if not locked:
                    status = "rate_limited"
                    return _error(status)
                stage = "quota"
                admitted = connection.scalar(ADMIT_QUERY, {"owner": account.account_id, "maximum": quota})
                if not admitted:
                    status = "rate_limited"
                    return _error(status)
                try:
                    if delegated is not None and tool in ("streams", "sync", "sync_status"):
                        stage = "delegated_api"
                        return tool_result(getattr(delegated, tool)(digest, *args, **kwargs))
                    stage = "training_read"
                    reads = TrainingReads(connection, account.account_id, cursor_key)
                    return tool_result(getattr(reads, tool)(*args, **kwargs))
                except ReadError as error:
                    status = str(error)
                    if status in ("invalid_token", "insufficient_scope"):
                        return _challenge(host, status, "Reconnect your Veloclicks account.")
                    return _error(status)
        except Exception as error:
            original = getattr(error, "orig", error)
            sqlstate = getattr(original, "pgcode", None) or getattr(original, "sqlstate", None)
            if not isinstance(sqlstate, str) or not fullmatch(r"[A-Z0-9]{5}", sqlstate):
                sqlstate = "unknown"
            logger.error("mcp_store_failure request_id=%s tool=%s stage=%s exception=%s driver_exception=%s sqlstate=%s",
                         request_id, tool, stage, type(error).__name__, type(original).__name__, sqlstate)
            status = "training_store_unavailable"
            return _error(status)
        finally:
            logger.info("mcp_tool request_id=%s tool=%s status=%s latency_ms=%.1f",
                        request_id, tool, status, (perf_counter() - started) * 1000)

    async def read(tool, *args, **kwargs):
        return await anyio.to_thread.run_sync(execute, TOKEN.get(), tool, args, kwargs)

    register_tools(server, read)
    if delegated is not None:
        register_stream_tool(server, read)
        register_sync_tools(server, read)
    sdk = server.streamable_http_app()

    async def app(scope, receive, send):
        if scope["type"] != "http":
            await sdk(scope, receive, send)
            return
        headers = scope["headers"]
        if any(key.lower() == b"origin" for key, _ in headers):
            await Response(status_code=403)(scope, receive, send)
            return
        if scope["path"] == METADATA_PATH and scope["method"] == "GET":
            await JSONResponse({"resource": resource, "authorization_servers": [issuer],
                                "scopes_supported": [READ_SCOPE], "bearer_methods_supported": ["header"]},
                               headers={"Cache-Control": "no-store"})(scope, receive, send)
            return
        if scope["path"] != "/mcp":
            await Response(status_code=404)(scope, receive, send)
            return
        if scope["method"] != "POST":
            await Response(status_code=405, headers={"Allow": "POST"})(scope, receive, send)
            return
        context = TOKEN.set(_token(headers))
        try:
            await sdk(scope, receive, send)
        finally:
            TOKEN.reset(context)
    return app


@lru_cache(maxsize=1)
def configuration(parameter):
    """Fetch the scoped OAuth resource configuration once per warm invocation environment."""
    import boto3
    config = json.loads(boto3.client("ssm").get_parameter(
        Name=parameter, WithDecryption=True,
    )["Parameter"]["Value"])
    engine = create_engine(config["database_url"], pool_size=1, max_overflow=0, pool_timeout=2,
                           pool_pre_ping=True, hide_parameters=True,
                           connect_args={"connect_timeout": 3})
    return engine, config


def handler(event, context):
    """Reject unmapped hosts and oversized or malformed events before ASGI dispatch."""
    host = os.getenv("MCP_HOST", HOST)
    if (event.get("version") != "2.0" or event.get("requestContext", {}).get("domainName") != host
            or event.get("rawQueryString")):
        return {"statusCode": 404, "body": "", "headers": {"Cache-Control": "no-store"}}
    body = event.get("body") or ""
    if not isinstance(body, str) or event.get("isBase64Encoded") or len(body.encode()) > 16_384:
        return {"statusCode": 413, "body": "", "headers": {"Cache-Control": "no-store"}}
    try:
        logging.getLogger("mcp").propagate = False
        engine, config = configuration(os.environ["MCP_CONFIG_PARAMETER"])
        delegated = None
        if url := os.getenv("MCP_DELEGATED_API_URL"):
            from delegated_api import DelegatedAPI
            delegated = DelegatedAPI(url, os.environ["AWS_REGION"])
        app = create_app(engine, client_id=config["client_id"], cursor_key=config["cursor_key"],
                         quota=int(config.get("calls_per_minute", 60)), host=host,
                         issuer=os.getenv("OAUTH_ISSUER", ISSUER), delegated=delegated)
        response = Mangum(app, lifespan="on")(event, context)
        response.setdefault("headers", {})["cache-control"] = "no-store"
        if response.get("statusCode") == 200 and not response.get("isBase64Encoded"):
            # Convert rate outcomes at the transport boundary while keeping other tool errors JSON-RPC.
            try:
                payload = json.loads(response.get("body", ""))
                result = payload.get("result", {})
                challenges = result.get("_meta", {}).get("mcp/www_authenticate", [])
                if challenges:
                    response["headers"]["www-authenticate"] = challenges[0]
                if result.get("isError") and result.get("content") == [{"type": "text", "text": "rate_limited"}]:
                    response["statusCode"] = 429
                    response["headers"]["retry-after"] = "60"
            except (ValueError, AttributeError):
                pass
        return response
    except Exception:
        logger.error("mcp_gateway status=unavailable")
        return {"statusCode": 503, "body": "", "headers": {"Cache-Control": "no-store", "Retry-After": "5"}}
