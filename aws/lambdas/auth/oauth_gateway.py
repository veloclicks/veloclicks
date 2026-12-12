"""Lazy API Gateway wiring for the isolated Authlib Flask application."""

from contextlib import closing, contextmanager
from functools import lru_cache
import json
import os
from urllib.parse import urlsplit

ISSUER = "https://oauth.veloclicks.com"
RESOURCE = "https://mcp.veloclicks.com/mcp"
OAUTH_PATHS = frozenset({"/.well-known/oauth-authorization-server", "/oauth/authorize", "/oauth/token", "/oauth/revoke", "/oauth/disconnect"})


@lru_cache(maxsize=1)
def application(parameter, issuer, resource):
    """Load one SSM configuration and build the OAuth-only handler."""
    import boto3
    import psycopg2
    from psycopg2.extras import RealDictCursor
    from apig_wsgi import make_lambda_handler
    from handler import get_auth_service
    from oauth_app import Client, create_oauth_app

    config = json.loads(boto3.client("ssm").get_parameter(
        Name=parameter, WithDecryption=True,
    )["Parameter"]["Value"])

    @contextmanager
    def transaction():
        """Keep OAuth work atomic without modifying the web connection."""
        with closing(psycopg2.connect(
            config["database_url"], cursor_factory=RealDictCursor, connect_timeout=3,
        )) as db, db:
            # PgBouncer rejects timeout settings in the connection startup packet.
            with db.cursor() as cursor:
                cursor.execute("SET LOCAL statement_timeout = '2500ms'")
                cursor.execute("SET LOCAL lock_timeout = '1500ms'")
            yield db

    def authenticate(identifier, password):
        return get_auth_service().verify_credentials(identifier, password, unambiguous=True)

    return make_lambda_handler(create_oauth_app(
        issuer=issuer, resource=resource, transaction=transaction, authenticate=authenticate,
        client=Client(config["client_id"], config["redirect_uri"], config["client_secret_digest"]),
        cookie_key=config["cookie_key"],
    ))


def handle(event, context):
    """Require the mapped OAuth host and preserve API Gateway request semantics."""
    parameter = os.getenv("OAUTH_CONFIG_PARAMETER")
    issuer = os.getenv("OAUTH_ISSUER", ISSUER)
    resource = os.getenv("MCP_RESOURCE", RESOURCE)
    hostname = urlsplit(issuer).hostname
    if not parameter or event.get("requestContext", {}).get("domainName") != hostname:
        return {"statusCode": 404, "body": "", "headers": {"Cache-Control": "no-store"}}
    event = dict(event)
    headers = {key: value for key, value in (event.get("multiValueHeaders") or {
        key: [value] for key, value in (event.get("headers") or {}).items()
    }).items() if key.lower() not in ("host", "x-forwarded-proto")}
    if sum(len(values) for key, values in headers.items() if key.lower() == "authorization") > 1:
        return {"statusCode": 400, "body": "", "headers": {"Cache-Control": "no-store"}}
    headers["host"] = [hostname]
    headers["x-forwarded-proto"] = ["https"]
    event["multiValueHeaders"] = headers
    try:
        return application(parameter, issuer, resource)(event, context)
    except Exception:
        request_id = getattr(context, "aws_request_id", None)
        print(json.dumps({"event": "oauth_request_failed", "request_id": request_id}))
        return {"statusCode": 503, "body": '{"error":"temporarily_unavailable"}',
                "headers": {"Content-Type": "application/json", "Cache-Control": "no-store", "Retry-After": "5"}}
