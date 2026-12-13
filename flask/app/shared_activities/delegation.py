"""Shared OAuth grant lookup and bounds for delegated training tools."""

from typing import Literal, get_args

from sqlalchemy import text

READ_SCOPE = "activities:read"
GRANT_HEADER = "X-Veloclicks-Grant"
StreamName = Literal["time", "watts", "heartrate", "cadence", "grade_smooth", "altitude", "distance"]
STREAM_NAMES = get_args(StreamName)
DEFAULT_STREAMS = ("watts", "heartrate", "cadence")
AGGREGATION_SECONDS = (1, 5, 30, 60)
MAX_STREAM_END = 86_400
MAX_STREAM_POINTS = 240
MAX_DELEGATED_BYTES = 20_000

ACCESS_QUERY = text("""
    SELECT account_id, scope FROM vc_mcp_active_access
    WHERE access_digest=:digest AND issuer=:issuer AND resource=:resource AND client_id=:client_id
""")
