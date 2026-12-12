"""PostgreSQL transaction operations for OAuth grants and hashed credentials."""

from hashlib import sha256


def digest(value: str) -> str:
    """Store only a digest of high-entropy OAuth secrets."""
    return sha256(value.encode()).hexdigest()


class OAuthStore:
    """Run OAuth persistence within the caller's explicit transaction."""

    def __init__(self, connection):
        self.connection = connection

    def query(self, sql, *parameters):
        """Execute fixed SQL with bound values and read any single result."""
        with self.connection.cursor() as cursor:
            cursor.execute(sql, parameters)
            return cursor.fetchone() if cursor.description else None

    def flow(self, csrf, fingerprint):
        """Persist a browser authorization transaction for five minutes."""
        self.query("""INSERT INTO vc_oauth_flow (digest, fingerprint, expires_at)
                      VALUES (%s, %s, now() + interval '5 minutes')""", digest(csrf), fingerprint)

    def consume_flow(self, csrf, fingerprint):
        """Consume the matching browser transaction only once."""
        return self.query("""DELETE FROM vc_oauth_flow WHERE digest=%s AND fingerprint=%s
                             AND expires_at > now() RETURNING digest""", digest(csrf), fingerprint)

    def budget(self, key, maximum):
        """Atomically count attempts in a database-clock one-minute window."""
        row = self.query("""INSERT INTO vc_oauth_budget (bucket, minute, attempts)
                            VALUES (%s, date_trunc('minute', now()), 1)
                            ON CONFLICT (bucket, minute) DO UPDATE
                            SET attempts = LEAST(601, vc_oauth_budget.attempts + 1)
                            RETURNING attempts""", key)
        return row["attempts"] <= maximum

    def save_code(self, code, client, user, redirect_uri, scope, resource, challenge):
        """Bind a code to the consented account, client, resource and PKCE challenge."""
        self.query("""INSERT INTO vc_oauth_code
                      (digest, client_id, user_id, redirect_uri, scope, resource, challenge, expires_at)
                      VALUES (%s,%s,%s,%s,%s,%s,%s,now()+interval '5 minutes')""",
                   digest(code), client, user, redirect_uri, scope, resource, challenge)

    def code(self, value, client):
        """Lock an unspent code until its exchange commits or rolls back."""
        return self.query("""SELECT * FROM vc_oauth_code WHERE digest=%s AND client_id=%s
                             AND expires_at > now() FOR UPDATE""", digest(value), client)

    def consume_code(self, credential):
        """Invalidate the code in the same transaction that issues the token."""
        self.query("DELETE FROM vc_oauth_code WHERE digest=%s", credential["digest"])

    def token(self, token, client, *, refresh=False):
        """Lock the grant before returning a token, serializing family rotations."""
        column = "refresh_digest" if refresh else "access_digest"
        found = self.query(f"""SELECT t.grant_id FROM vc_oauth_token t
                              JOIN vc_oauth_grant g ON g.id=t.grant_id
                              WHERE t.{column}=%s AND g.client_id=%s""", digest(token), client)
        if found is None:
            return None
        grant = self.query("""SELECT id FROM vc_oauth_grant
                              WHERE id=%s AND revoked_at IS NULL AND expires_at>now()
                              FOR UPDATE""", found["grant_id"])
        if grant is None:
            return None
        return self.query(f"""SELECT t.*, g.client_id, g.user_id, g.resource, g.issuer
                              FROM vc_oauth_token t JOIN vc_oauth_grant g ON g.id=t.grant_id
                              WHERE t.{column}=%s AND g.id=%s""", digest(token), grant["id"])

    def revoke(self, grant_id):
        """Revoke the whole family, including any currently issued access token."""
        self.query("UPDATE vc_oauth_grant SET revoked_at=now() WHERE id=%s", grant_id)

    def disconnect(self, user, client, issuer, resource):
        """Revoke the signed-in account's grants for this client and resource."""
        self.query("""UPDATE vc_oauth_grant SET revoked_at=now()
                      WHERE user_id=%s AND client_id=%s AND issuer=%s AND resource=%s AND revoked_at IS NULL""",
                   user, client, issuer, resource)

    def spend_refresh(self, credential):
        """Record refresh consumption for replay detection until the family expires."""
        self.query("UPDATE vc_oauth_token SET spent_at=now() WHERE refresh_digest=%s",
                   credential["refresh_digest"])

    def save_tokens(self, token, *, client, user, issuer, resource, grant_id=None):
        """Persist only digests and preserve the family lifetime on refresh."""
        if grant_id is None:
            grant = self.query("""INSERT INTO vc_oauth_grant
                                 (client_id,user_id,issuer,resource,expires_at)
                                 VALUES (%s,%s,%s,%s,now()+interval '30 days') RETURNING id""",
                               client, user, issuer, resource)
            grant_id = grant["id"]
        self.query("""INSERT INTO vc_oauth_token
                      (access_digest, refresh_digest, grant_id, scope, access_expires_at)
                      VALUES (%s,%s,%s,%s,now()+%s*interval '1 second')""",
                   digest(token["access_token"]), digest(token["refresh_token"]), grant_id,
                   token["scope"], token["expires_in"])
