"""Authenticate IAM-signed app calls and resolve their live OAuth account."""

from functools import wraps
from os import getenv
from re import fullmatch

from flask import g, jsonify, request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.models import db
from app.shared_activities.delegation import ACCESS_QUERY, GRANT_HEADER, READ_SCOPE


def require_delegated_auth(view):
    """Accept only Gateway's WSGI principal and a live grant for this MCP resource."""
    @wraps(view)
    def decorated(*args, **kwargs):
        role = fullmatch(r"arn:([^:]+):iam::([0-9]{12}):role/(.+)", getenv("MCP_DELEGATE_ROLE_ARN", ""))
        # Zappa sets REMOTE_USER from REST API Gateway identity.userArn. A client
        # header named Remote-User becomes HTTP_REMOTE_USER, a separate value.
        principal = request.environ.get("REMOTE_USER", "")
        if role is None:
            return jsonify(error="delegation_disabled"), 403
        prefix = f"arn:{role[1]}:sts::{role[2]}:assumed-role/{role[3].rsplit('/', 1)[-1]}/"
        if not principal.startswith(prefix) or not fullmatch(r"[A-Za-z0-9+=,.@_-]{2,64}", principal[len(prefix):]):
            return jsonify(error="forbidden"), 403

        digest = request.headers.get(GRANT_HEADER, "")
        config = {name: getenv(key, "") for name, key in (
            ("issuer", "MCP_OAUTH_ISSUER"), ("resource", "MCP_RESOURCE"), ("client_id", "MCP_OAUTH_CLIENT_ID"),
        )}
        if not all(config.values()) or not fullmatch(r"[a-f0-9]{64}", digest):
            return jsonify(error="invalid_token"), 401
        try:
            if db.session.get_bind().dialect.name == "postgresql":
                db.session.execute(text("SET LOCAL lock_timeout = '2s'"))
                db.session.execute(text("SET LOCAL statement_timeout = '4s'"))
            grant = db.session.execute(ACCESS_QUERY, dict(config, digest=digest)).one_or_none()
        except SQLAlchemyError:
            db.session.rollback()
            return jsonify(error="training_store_unavailable"), 503
        if grant is None:
            return jsonify(error="invalid_token"), 401
        if READ_SCOPE not in grant.scope.split():
            return jsonify(error="insufficient_scope"), 403
        g.user_id = grant.account_id
        return view(*args, **kwargs)
    return decorated
