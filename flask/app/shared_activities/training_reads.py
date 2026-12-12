"""Bounded owner-scoped reads over the existing activity and analytics schema."""

from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone

from itsdangerous import BadData, URLSafeTimedSerializer
from sqlalchemy import BigInteger, Column, Integer, MetaData, Table, Text, and_, case, func, select, tuple_

from .entitlement import history_predicate, utc_naive
from .schema import activities, users
from .stored_analytics import WORKOUT_TYPES, activity_view

analytics = Table(
    "vc_activity_analytics", MetaData(),
    Column("activity_id", BigInteger), Column("user_id", Integer),
    Column("classification_data", Text), Column("execution_data", Text),
)
MAX_RANGE = timedelta(days=732)
SCAN_LIMIT = 100
AGGREGATE_LIMIT = 2000
PAGE_LIMIT = 25
MAX_BLOB_CHARS = 256_000


class ReadError(ValueError):
    """Stable, non-sensitive domain error returned by a read tool."""


@dataclass(frozen=True)
class ActivityFilters:
    """Exact type and inclusive minimums applied to the selected UTC window."""

    activity_type: str | None = None
    workout_type: str | None = None
    min_duration_s: int | None = None
    min_interval_count: int | None = None
    min_interval_duration_s: int | None = None
    min_interval_power_w: int | None = None

    def matches(self, activity: dict) -> bool:
        """Treat absent metrics as ineligible for a numeric filter."""
        if self.workout_type and activity["workout_type"] != self.workout_type:
            return False
        info = activity["interval_summary"] or {}
        return all(minimum is None or (value is not None and value >= minimum) for minimum, value in (
            (self.min_interval_count, info.get("interval_count")),
            (self.min_interval_duration_s, info.get("avg_interval_duration_s")),
            (self.min_interval_power_w, info.get("avg_interval_power_w")),
        ))


def _window(date_from: str, date_to: str) -> tuple[datetime, datetime]:
    """Accept ISO dates or timezone-qualified timestamps and bound elapsed range."""
    def parse(value: str) -> datetime:
        """Treat a date as UTC midnight and normalize offset timestamps."""
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is None and value != stamp.date().isoformat():
            raise ValueError
        return utc_naive(stamp)

    try:
        lower, upper = parse(date_from), parse(date_to)
    except (TypeError, ValueError, OverflowError) as error:
        raise ReadError("invalid_date_window") from error
    if lower.year < 1970 or lower >= upper or upper - lower > MAX_RANGE:
        raise ReadError("invalid_date_window")
    return lower, upper


def _bounded_blob(column):
    """Prevent oversized persisted evidence from entering the application."""
    return case((func.length(column) <= MAX_BLOB_CHARS, column)).label(column.name)


class TrainingReads:
    """Query training data using an adapter-owned SQLAlchemy connection."""

    def __init__(self, connection, user_id: int, cursor_secret: str):
        self.connection = connection
        self.user_id = user_id
        self.signer = URLSafeTimedSerializer(cursor_secret, salt="training-reads-v1")

    def profile(self) -> dict:
        """Return current threshold values and access tier, with unknown effective dates."""
        row = self.connection.execute(select(
            users.c.ftp, users.c.max_heart_rate, users.c.resting_heart_rate, users.c.membership_type,
        ).where(users.c.id == self.user_id)).one_or_none()
        if row is None:
            raise ReadError("profile_not_found")
        return {"current_ftp_w": row.ftp, "max_hr_bpm": row.max_heart_rate,
                "resting_hr_bpm": row.resting_heart_rate, "membership": row.membership_type,
                "effective_date_utc": None}

    def _activities(self):
        """Build the common ownership and current-history constraint for every ride read."""
        a, x = activities.c, analytics.c
        return select(
            a.id, a.name, a.type, a.start_date, a.elapsed_time, a.moving_time,
            a.average_heartrate, a.average_cadence, a.average_watts, a.weighted_average_watts, a.ftp,
            x.activity_id.is_not(None).label("has_analytics"),
            x.execution_data.is_not(None).label("has_execution"),
            _bounded_blob(x.classification_data), _bounded_blob(x.execution_data),
        ).select_from(activities.outerjoin(
            analytics, and_(x.activity_id == a.id, x.user_id == a.user_id),
        )).where(
            a.user_id == self.user_id, a.start_date.is_not(None),
            history_predicate(a.start_date, users.c.id, users.c.membership_type, self.user_id),
        )

    def get(self, activity_id: int, *, detail=False) -> dict:
        """Return one entitled activity and optional bounded per-rep evidence."""
        if type(activity_id) is not int or not 0 < activity_id < 2**63:
            raise ReadError("invalid_activity_id")
        row = self.connection.execute(self._activities().where(activities.c.id == activity_id)).mappings().one_or_none()
        if row is None:
            raise ReadError("activity_not_found")
        return activity_view(row, detail=detail)

    def search(self, date_from: str, date_to: str, filters: ActivityFilters, *, limit=10, cursor=None) -> dict:
        """Page newest first and permit sparse pages when evidence filters are selective."""
        lower, upper = _window(date_from, date_to)
        if not 1 <= limit <= PAGE_LIMIT:
            raise ReadError("invalid_page_size")
        if filters.workout_type and filters.workout_type not in WORKOUT_TYPES | {"unknown"}:
            raise ReadError("invalid_workout_type")
        a = activities.c
        query = self._activities().where(a.start_date >= lower, a.start_date < upper)
        if filters.activity_type:
            query = query.where(a.type == filters.activity_type)
        if filters.min_duration_s is not None:
            query = query.where(a.elapsed_time >= filters.min_duration_s)
        scope = [self.user_id, lower.isoformat(), upper.isoformat(), asdict(filters)]
        if cursor is not None:
            try:
                if len(cursor) > 2048:
                    raise ValueError
                cursor_scope, stamp, activity_id = self.signer.loads(cursor, max_age=3600)
                boundary = datetime.fromisoformat(stamp)
                if cursor_scope != scope or not lower <= boundary < upper or type(activity_id) is not int:
                    raise ValueError
            except (BadData, TypeError, ValueError) as error:
                raise ReadError("invalid_activity_cursor") from error
            query = query.where(tuple_(a.start_date, a.id) < (boundary, activity_id))
        query = query.order_by(a.start_date.desc(), a.id.desc()).limit(SCAN_LIMIT + 1)
        matches, continuation, last = [], None, None
        with self.connection.execute(query.execution_options(yield_per=16)) as result:
            for index, row in enumerate(result.mappings()):
                if index == SCAN_LIMIT or len(matches) == limit:
                    continuation = self.signer.dumps([scope, last["start_date"].isoformat(), last["id"]])
                    break
                last = row
                view = activity_view(row)
                if filters.matches(view):
                    matches.append(view)
        return {"activities": matches, "next_cursor": continuation}

    def summary(self, date_from: str, date_to: str) -> dict:
        """Aggregate entitled rows and expose observed counts beside sums."""
        lower, upper = _window(date_from, date_to)
        date = activities.c.start_date
        query = self._activities().where(date >= lower, date < upper).limit(AGGREGATE_LIMIT + 1)
        fields = ("elapsed_s", "moving_s", "power_tss", "hr_covered_s", "power_covered_s")
        totals, observed, types = Counter(), Counter(), Counter()
        elapsed_with_coverage, paired_covered = Counter(), Counter()
        with self.connection.execute(query.execution_options(yield_per=16)) as result:
            for index, row in enumerate(result.mappings()):
                if index == AGGREGATE_LIMIT:
                    raise ReadError("summary_window_too_dense")
                view = activity_view(row)
                types[view["workout_type"]] += 1
                for field in fields:
                    if view[field] is not None:
                        observed[field] += 1
                        totals[field] += view[field]
                for signal in ("hr", "power"):
                    if view[f"{signal}_covered_s"] is not None and view["elapsed_s"] is not None:
                        elapsed_with_coverage[signal] += view["elapsed_s"]
                        paired_covered[signal] += view[f"{signal}_covered_s"]
        return {
            "date_from_utc": lower.isoformat() + "Z", "date_to_utc": upper.isoformat() + "Z",
            "activity_count": sum(types.values()), "workout_type_counts": dict(types),
            "totals": {field: round(totals[field], 2) if observed[field] else None for field in fields},
            "observed_activity_counts": {field: observed[field] for field in fields},
            "paired_covered_s": {signal: round(paired_covered[signal], 2)
                                 for signal in ("hr", "power")},
            "coverage_elapsed_s": {signal: round(elapsed_with_coverage[signal], 2)
                                   for signal in ("hr", "power")},
        }
