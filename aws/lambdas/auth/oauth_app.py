"""Authlib browser authorization and token endpoints for the Veloclicks MCP client."""

from dataclasses import dataclass
from datetime import timedelta
from functools import wraps
from hashlib import sha256
import hmac
import json
import re
import secrets
from types import SimpleNamespace
from urllib.parse import urlencode, urlsplit

from authlib.integrations.flask_oauth2 import AuthorizationServer
from authlib.oauth2.rfc6749 import InvalidRequestError, OAuth2Error, grants
from authlib.oauth2.rfc7009 import RevocationEndpoint
from authlib.oauth2.rfc7636 import CodeChallenge
from flask import Flask, Response, abort, g, jsonify, render_template_string, request, session

from oauth_store import OAuthStore, digest

READ_SCOPE = "activities:read"
AUTH_METHOD = "client_secret_basic"
BROWSER_FIELDS = {"client_id", "redirect_uri", "response_type", "scope", "resource",
                  "state", "code_challenge", "code_challenge_method"}
AUTH_FORM = """
<!doctype html><html lang="en"><title>{{ title }}</title>
<h1>{{ title }}</h1>
<p>{{ explanation }}</p>
<form method="post" action="{{ action }}">
<input type="hidden" name="csrf" value="{{ csrf }}">
<label>Veloclicks username or email <input name="identifier" autocomplete="username" required maxlength="254"></label>
<label>Password <input name="password" type="password" autocomplete="current-password" required maxlength="512"></label>
<button name="decision" value="allow">{{ submit }}</button>
{% if show_cancel %}<button name="decision" value="deny" formnovalidate>Cancel</button>{% endif %}
</form></html>
"""


@dataclass(frozen=True)
class Client:
    """One provisioned confidential client with an exact registered callback."""

    client_id: str
    redirect_uri: str
    secret_digest: str

    def check_client_secret(self, secret):
        return hmac.compare_digest(self.secret_digest, digest(secret))

    def check_endpoint_auth_method(self, method, endpoint):
        return method == AUTH_METHOD

    def check_redirect_uri(self, uri):
        return uri == self.redirect_uri

    def get_default_redirect_uri(self):
        return None

    def check_response_type(self, response_type):
        return response_type == "code"

    def check_grant_type(self, grant_type):
        return grant_type in ("authorization_code", "refresh_token")

    def get_allowed_scope(self, scope):
        return READ_SCOPE if scope == READ_SCOPE else ""

    def get_client_id(self):
        return self.client_id


class Credential:
    """Adapt a locked code or token row to the Authlib grant interfaces."""

    def __init__(self, row):
        self.row = row

    def get_scope(self):
        return self.row["scope"]

    def get_redirect_uri(self):
        return self.row["redirect_uri"]

    def check_client(self, client):
        return self.row["client_id"] == client.client_id


class RequiredS256(CodeChallenge):
    """Require S256 for the confidential client as well as valid verification."""

    SUPPORTED_CODE_CHALLENGE_METHOD = ["S256"]

    def validate_code_challenge(self, grant, redirect_uri):
        if grant.request.payload.data.get("code_challenge_method") != "S256":
            raise InvalidRequestError("S256 PKCE is required.")
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", grant.request.payload.data.get("code_challenge", "")):
            raise InvalidRequestError("An S256 challenge is required.")
        super().validate_code_challenge(grant, redirect_uri)

    def validate_code_verifier(self, grant, result):
        if not grant.request.form.get("code_verifier"):
            raise InvalidRequestError("A PKCE verifier is required.")
        super().validate_code_verifier(grant, result)

    def get_authorization_code_challenge(self, authorization_code):
        return authorization_code.row["challenge"]

    def get_authorization_code_challenge_method(self, authorization_code):
        return "S256"


def create_oauth_app(*, issuer, resource, client, cookie_key, transaction, authenticate):
    """Wire Authlib into the OAuth-only Flask application and injected account/store adapters."""
    issuer_url, resource_url, redirect_url = (urlsplit(url) for url in (issuer, resource, client.redirect_uri))
    if (any(url.scheme != "https" or not url.hostname or url.username or url.fragment
            for url in (issuer_url, resource_url, redirect_url))
            or issuer_url.path or issuer_url.query or resource_url.query or not resource_url.path
            or len(cookie_key.encode()) < 32 or not re.fullmatch(r"[0-9a-f]{64}", client.secret_digest)):
        raise ValueError("invalid_oauth_configuration")
    app = Flask(__name__)
    app.config.update(SECRET_KEY=cookie_key, SESSION_COOKIE_NAME="__Host-vc_oauth",
                      SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True,
                      SESSION_COOKIE_SAMESITE="Lax", PERMANENT_SESSION_LIFETIME=timedelta(minutes=5),
                      MAX_CONTENT_LENGTH=8192, OAUTH2_SCOPES_SUPPORTED=[READ_SCOPE],
                      OAUTH2_REFRESH_TOKEN_GENERATOR=True,
                      OAUTH2_TOKEN_EXPIRES_IN={"authorization_code": 600, "refresh_token": 600})

    def store():
        return g.oauth_store

    def transactional(fn):
        @wraps(fn)
        def run(*args, **kwargs):
            with transaction() as db:
                g.oauth_store = OAuthStore(db)
                return fn(*args, **kwargs)
        return run

    def save_token(token, oauth_request):
        prior = getattr(oauth_request, "refresh_token", None)
        store().save_tokens(token, client=oauth_request.client.client_id, user=oauth_request.user.id,
                            issuer=issuer, resource=resource, grant_id=prior.row["grant_id"] if prior else None)

    server = AuthorizationServer(app, query_client=lambda value: client if value == client.client_id else None,
                                 save_token=save_token)

    class AuthorizationCode(grants.AuthorizationCodeGrant):
        TOKEN_ENDPOINT_AUTH_METHODS = [AUTH_METHOD]

        def save_authorization_code(self, code, oauth_request):
            store().save_code(code, oauth_request.client.client_id, oauth_request.user.id,
                              oauth_request.payload.redirect_uri, oauth_request.scope, resource,
                              oauth_request.payload.data["code_challenge"])

        def query_authorization_code(self, value, oauth_client):
            row = store().code(value, oauth_client.client_id)
            return Credential(row) if row and row["resource"] == resource else None

        def delete_authorization_code(self, authorization_code):
            store().consume_code(authorization_code.row)

        def authenticate_user(self, authorization_code):
            return SimpleNamespace(id=authorization_code.row["user_id"])

    class RefreshToken(grants.RefreshTokenGrant):
        TOKEN_ENDPOINT_AUTH_METHODS = [AUTH_METHOD]
        INCLUDE_NEW_REFRESH_TOKEN = True

        def authenticate_refresh_token(self, value):
            row = store().token(value, client.client_id, refresh=True)
            if row is None or row["resource"] != resource or row["issuer"] != issuer:
                return None
            if row["spent_at"] is not None:
                store().revoke(row["grant_id"])
                return None
            return Credential(row)

        def authenticate_user(self, credential):
            return SimpleNamespace(id=credential.row["user_id"])

        def revoke_old_credential(self, refresh_token):
            store().spend_refresh(refresh_token.row)

    class Revoke(RevocationEndpoint):
        CLIENT_AUTH_METHODS = [AUTH_METHOD]

        def query_token(self, value, token_type_hint):
            row = store().token(value, client.client_id, refresh=True) or store().token(value, client.client_id)
            return Credential(row) if row and row["issuer"] == issuer and row["resource"] == resource else None

        def revoke_token(self, token, oauth_request):
            store().revoke(token.row["grant_id"])

    server.register_grant(AuthorizationCode, [RequiredS256()])
    server.register_grant(RefreshToken)
    server.register_endpoint(Revoke)

    @app.before_request
    def verify_host():
        """Accept only the configured HTTPS issuer host."""
        if request.host != issuer_url.netloc or not request.is_secure or len(request.query_string) > 4096:
            abort(400)

    @app.after_request
    def secure_response(response):
        """Keep login, consent and OAuth credentials out of caches and referrers."""
        # Chromium also checks form-action against the redirect after a POST.
        # Allow only the registered HTTPS callback origin on the consent page.
        form_action = "'self'"
        if request.path == "/oauth/authorize":
            form_action += f" {redirect_url.scheme}://{redirect_url.netloc}"
        response.headers.update({"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                 "X-Content-Type-Options": "nosniff",
                                 "Content-Security-Policy": f"default-src 'none'; form-action {form_action}; frame-ancestors 'none'; base-uri 'none'"})
        return response

    @app.get("/.well-known/oauth-authorization-server")
    def metadata():
        return jsonify(issuer=issuer, authorization_endpoint=issuer + "/oauth/authorize",
                       token_endpoint=issuer + "/oauth/token", revocation_endpoint=issuer + "/oauth/revoke",
                       response_types_supported=["code"], scopes_supported=[READ_SCOPE],
                       grant_types_supported=["authorization_code", "refresh_token"],
                       token_endpoint_auth_methods_supported=[AUTH_METHOD],
                       revocation_endpoint_auth_methods_supported=[AUTH_METHOD],
                       code_challenge_methods_supported=["S256"])

    def budget(kind, identity, maximum):
        key = hmac.new(cookie_key.encode(), f"{kind}:{identity}".encode(), sha256).hexdigest()
        return store().budget(key, maximum)

    def invalid(error, status=400):
        return jsonify(error=error), status

    @app.get("/oauth/authorize")
    @app.post("/oauth/authorize")
    @transactional
    def authorize():
        """Validate a request and bind explicit browser consent to its original fields."""
        if not budget("authorize", request.remote_addr, 30):
            return invalid("temporarily_unavailable", 429)
        if not BROWSER_FIELDS.issubset(request.args) or any(len(values) != 1 for _, values in request.args.lists()):
            return invalid("invalid_request")
        if request.args["resource"] != resource:
            return invalid("invalid_target")
        if request.args["scope"] != READ_SCOPE:
            return invalid("invalid_scope")
        if not request.args["state"]:
            return invalid("invalid_request")
        try:
            consent_grant = server.get_consent_grant()
        except OAuth2Error as error:
            return invalid(error.error)
        fingerprint = digest(json.dumps(request.args.to_dict(), sort_keys=True))
        if request.method == "GET":
            session.clear()
            session.permanent = True
            session["csrf"] = csrf = secrets.token_urlsafe(32)
            store().flow(csrf, fingerprint)
            return render_template_string(AUTH_FORM, csrf=csrf, action="/oauth/authorize?" + urlencode(request.args),
                                          title="Connect Veloclicks to ChatGPT", submit="Sign in and allow",
                                          explanation="Allow this connection to read your athlete profile and activity history.",
                                          show_cancel=True)
        if request.mimetype != "application/x-www-form-urlencoded" or set(request.form) - {"csrf", "identifier", "password", "decision"}:
            return invalid("invalid_request")
        if any(len(values) != 1 for _, values in request.form.lists()):
            return invalid("invalid_request")
        csrf = request.form.get("csrf", "")
        if not csrf or not hmac.compare_digest(csrf, session.get("csrf", "")):
            return invalid("invalid_request")
        if request.form.get("decision") == "deny":
            if not store().consume_flow(csrf, fingerprint):
                return invalid("invalid_request")
            session.clear()
            return server.create_authorization_response(grant=consent_grant)
        identifier = request.form.get("identifier", "")
        password = request.form.get("password", "")
        if request.form.get("decision") != "allow" or not 0 < len(identifier) <= 254 or not 0 < len(password) <= 512:
            return invalid("invalid_request")
        if not budget("signin-source", request.remote_addr, 10) or not budget("signin-account", identifier.casefold(), 5):
            return invalid("temporarily_unavailable", 429)
        if not store().consume_flow(csrf, fingerprint):
            return invalid("invalid_request")
        session.clear()
        user = authenticate(identifier, password)
        if user is None:
            return Response("Sign-in failed. Start the connection again.", status=401)
        return server.create_authorization_response(grant_user=user, grant=consent_grant)

    @app.get("/oauth/disconnect")
    @app.post("/oauth/disconnect")
    @transactional
    def disconnect():
        """Let an account owner revoke their existing ChatGPT grants."""
        fingerprint = digest("disconnect")
        if request.args or not budget("disconnect", request.remote_addr, 15):
            return invalid("invalid_request")
        if request.method == "GET":
            session.clear()
            session.permanent = True
            session["csrf"] = csrf = secrets.token_urlsafe(32)
            store().flow(csrf, fingerprint)
            return render_template_string(AUTH_FORM, csrf=csrf, action="/oauth/disconnect",
                                          title="Disconnect ChatGPT", submit="Sign in and disconnect",
                                          explanation="Revoke this ChatGPT connection's access to your Veloclicks activity data.",
                                          show_cancel=False)
        if request.mimetype != "application/x-www-form-urlencoded" or any(len(values) != 1 for _, values in request.form.lists()):
            return invalid("invalid_request")
        csrf = request.form.get("csrf", "")
        identifier, password = request.form.get("identifier", ""), request.form.get("password", "")
        if (request.form.get("decision") != "allow" or not csrf
                or not hmac.compare_digest(csrf, session.get("csrf", ""))
                or not 0 < len(identifier) <= 254 or not 0 < len(password) <= 512):
            return invalid("invalid_request")
        if not budget("signin-source", request.remote_addr, 10) or not budget("signin-account", identifier.casefold(), 5):
            return invalid("temporarily_unavailable", 429)
        if not store().consume_flow(csrf, fingerprint):
            return invalid("invalid_request")
        session.clear()
        user = authenticate(identifier, password)
        if user is None:
            return Response("Sign-in failed. Start the disconnection again.", status=401)
        store().disconnect(user.id, client.client_id, issuer, resource)
        return Response("ChatGPT access has been revoked.", mimetype="text/plain")

    @app.post("/oauth/token")
    @app.post("/oauth/revoke")
    @transactional
    def token_endpoint():
        """Apply bounded form and resource policy before handing off to Authlib."""
        if request.mimetype != "application/x-www-form-urlencoded" or request.args:
            return invalid("invalid_request")
        if any(len(values) != 1 for _, values in request.form.lists()):
            return invalid("invalid_request")
        path = request.path
        if not budget(path, request.remote_addr, 60):
            return invalid("temporarily_unavailable", 429)
        if path == "/oauth/revoke":
            return server.create_endpoint_response("revocation")
        grant_type = request.form.get("grant_type")
        if grant_type == "authorization_code" and request.form.get("resource") != resource:
            return invalid("invalid_target")
        if grant_type == "refresh_token" and request.form.get("resource", resource) != resource:
            return invalid("invalid_target")
        if "scope" in request.form and request.form["scope"] != READ_SCOPE:
            return invalid("invalid_scope")
        return server.create_token_response()

    app.config["PROPAGATE_EXCEPTIONS"] = True
    return app
