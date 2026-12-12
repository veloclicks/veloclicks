"""Core projections of the existing activity and account tables."""

from sqlalchemy import BigInteger, Column, DateTime, Float, Integer, MetaData, String, Table

# The prototype mirrors the public projection of Flask's Activity.to_dict()
# without importing its ORM metadata. The parity tests cover schema drift.
ACTIVITY_DATES = ("start_date", "start_date_local")
ACTIVITY_MEASURES = (
    "distance", "elapsed_time", "moving_time", "average_speed", "max_speed",
    "average_watts", "max_watts", "weighted_average_watts", "average_heartrate",
    "max_heartrate", "suffer_score", "average_cadence", "total_elevation_gain",
    "elev_low", "elev_high", "tss",
)
activities = Table(
    "vc_strava_activity",
    MetaData(),
    Column("id", BigInteger),
    Column("user_id", Integer),
    Column("name", String),
    Column("type", String),
    Column("ftp", Integer),
    Column("rpe", Integer),
    *(Column(field, DateTime) for field in ACTIVITY_DATES),
    *(Column(field, Float(12, asdecimal=True)) for field in ACTIVITY_MEASURES),
)


users = Table(
    "vc_user", MetaData(), Column("id", Integer), Column("membership_type", String),
    Column("ftp", Integer), Column("max_heart_rate", Integer), Column("resting_heart_rate", Integer),
)
