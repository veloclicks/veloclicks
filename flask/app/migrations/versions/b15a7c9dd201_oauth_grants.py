"""Add isolated OAuth authorization state and token digests."""

from alembic import op
import sqlalchemy as sa

revision = "b15a7c9dd201"
down_revision = "6ed3c90b2a71"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "vc_oauth_flow", sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "vc_oauth_budget", sa.Column("bucket", sa.String(64), primary_key=True),
        sa.Column("minute", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("attempts", sa.Integer, nullable=False),
    )
    op.create_table(
        "vc_oauth_code", sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("client_id", sa.Text, nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("vc_user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("redirect_uri", sa.Text, nullable=False), sa.Column("scope", sa.Text, nullable=False),
        sa.Column("resource", sa.Text, nullable=False), sa.Column("challenge", sa.String(43), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "vc_oauth_grant", sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("client_id", sa.Text, nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("vc_user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("issuer", sa.Text, nullable=False), sa.Column("resource", sa.Text, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "vc_oauth_token", sa.Column("access_digest", sa.String(64), primary_key=True),
        sa.Column("refresh_digest", sa.String(64), unique=True, nullable=False),
        sa.Column("grant_id", sa.BigInteger, sa.ForeignKey("vc_oauth_grant.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scope", sa.Text, nullable=False),
        sa.Column("access_expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("spent_at", sa.DateTime(timezone=True)),
    )
    for table, column in (("flow", "expires_at"), ("budget", "minute"), ("code", "expires_at"),
                          ("grant", "expires_at"), ("token", "grant_id")):
        op.create_index(f"ix_vc_oauth_{table}_{column}", f"vc_oauth_{table}", [column])

    op.execute("""
        CREATE VIEW vc_mcp_active_access AS
        SELECT t.access_digest, g.user_id AS account_id, g.issuer, g.resource, g.client_id, t.scope
        FROM vc_oauth_token t JOIN vc_oauth_grant g ON g.id=t.grant_id
        WHERE g.revoked_at IS NULL AND g.expires_at > now() AND t.access_expires_at > now()
    """)
    op.execute("""
        CREATE FUNCTION vc_mcp_admit(account integer, maximum integer) RETURNS boolean
        LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog AS $abi$
          INSERT INTO public.vc_oauth_budget AS b (bucket, minute, attempts)
          VALUES ('mcp:' || account, date_trunc('minute', now()), 1)
          ON CONFLICT (bucket, minute) DO UPDATE SET attempts = LEAST(601, b.attempts + 1)
          RETURNING attempts <= LEAST(600, maximum)
        $abi$
    """)
    op.execute("REVOKE ALL ON FUNCTION vc_mcp_admit(integer, integer) FROM PUBLIC")


def downgrade():
    op.execute("DROP FUNCTION vc_mcp_admit(integer, integer)")
    op.execute("DROP VIEW vc_mcp_active_access")
    for name in ("token", "grant", "code", "budget", "flow"):
        op.drop_table(f"vc_oauth_{name}")
