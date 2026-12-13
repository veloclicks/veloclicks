"""Shared MCP tool registry and safe result serialization."""

import json
from typing import Annotated, Literal

from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import Field

from shared_activities.delegation import DEFAULT_STREAMS, MAX_STREAM_END, STREAM_NAMES, StreamName
from shared_activities.training_reads import ActivityFilters, PAGE_LIMIT, ReadError

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
DateInput = Annotated[str, Field(min_length=10, max_length=40)]
Minimum = Annotated[int, Field(ge=0, le=100_000)]


def tool_result(data: dict) -> CallToolResult:
    """Return structured data plus compact text for older clients."""
    body = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    if len(body.encode()) > 24_000:
        raise ReadError("response_too_large_reduce_page")
    return CallToolResult(content=[TextContent(type="text", text=body)], structuredContent=data)


def register_tools(server, read):
    """Attach four read-only schemas to a transport-specific read function."""
    @server.tool(annotations=READ_ONLY)
    async def get_athlete_profile() -> CallToolResult:
        """Read current FTP in watts, maximum/resting HR in bpm and membership. Unknown values are null."""
        return await read("profile")

    @server.tool(annotations=READ_ONLY)
    async def search_activities(
        date_from: DateInput,
        date_to: DateInput,
        activity_type: Annotated[str, Field(min_length=1, max_length=32)] | None = None,
        workout_type: Literal["endurance", "tempo", "threshold", "vo2", "unknown"] | None = None,
        min_duration_s: Minimum | None = None,
        min_interval_count: Minimum | None = None,
        min_interval_duration_s: Minimum | None = None,
        min_interval_power_w: Minimum | None = None,
        limit: Annotated[int, Field(ge=1, le=PAGE_LIMIT)] = 10,
        cursor: Annotated[str, Field(max_length=2048)] | None = None,
    ) -> CallToolResult:
        """Search a half-open UTC window up to 732 days, newest first.

        Type matches the stored activity type exactly. Minimums are inclusive.
        Interval filters use stored count, mean duration in seconds and mean measured watts.
        Continue with next_cursor even on an empty page. Missing metrics never match a minimum.
        """
        filters = ActivityFilters(activity_type, workout_type, min_duration_s, min_interval_count,
                                  min_interval_duration_s, min_interval_power_w)
        return await read("search", date_from, date_to, filters, limit=limit, cursor=cursor)

    @server.tool(annotations=READ_ONLY)
    async def get_activity(activity_id: Annotated[str, Field(pattern=r"^[1-9][0-9]{0,18}$")],
                           detail: bool = False) -> CallToolResult:
        """Read one activity by ID returned from search. Detail adds bounded reps and recoveries.

        Power provenance and stored analytics status are explicit. FTP is the ride's stored FTP.
        Missing metrics are null or omitted from optional evidence. No raw streams.
        """
        return await read("get", int(activity_id), detail=detail)

    @server.tool(annotations=READ_ONLY)
    async def get_training_summary(date_from: DateInput, date_to: DateInput) -> CallToolResult:
        """Aggregate an entitled half-open UTC window by stored classification and observed metrics.

        Durations and coverage use seconds. Power TSS uses verified power and stored ride FTP.
        Observed counts report how many rides contributed to each total.
        """
        return await read("summary", date_from, date_to)


def register_stream_tool(server, read):
    """Expose bounded historical comparisons on the remote transport."""
    @server.tool(annotations=READ_ONLY)
    async def get_activity_streams(
        activity_id: Annotated[str, Field(pattern=r"^[1-9][0-9]{0,18}$")],
        start_s: Annotated[int, Field(ge=0, lt=MAX_STREAM_END)],
        end_s: Annotated[int, Field(gt=0, le=MAX_STREAM_END)],
        streams: Annotated[list[StreamName], Field(min_length=1, max_length=len(STREAM_NAMES))] | None = None,
        aggregation_s: Literal[1, 5, 30, 60] = 30,
    ) -> CallToolResult:
        """Compare an owned historical ride by elapsed seconds, with an exclusive end.

        Request grade_smooth (%), altitude (m), and distance (cumulative m) for terrain comparisons.
        Buckets average observed signals except distance, which keeps its last observed reading
        without rebasing. One-second buckets retain native observations. Nulls mark missing data.
        Power provenance and elapsed coverage are separate. Continue at next_start_s if truncated.
        """
        return await read("streams", int(activity_id), start_s, end_s,
                          streams or list(DEFAULT_STREAMS), aggregation_s)


def register_sync_tools(server, read):
    """Expose manual sync and status through the authenticated remote transport."""
    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                            idempotentHint=False, openWorldHint=True))
    async def sync_activities() -> CallToolResult:
        """Queue a Strava sync only when the user explicitly asks to synchronise or import activities.

        Imports missing activities for the linked rider. Existing activities and analytics are preserved.
        Returns immediately with the actual enqueue outcome and account sync status.
        """
        return await read("sync")

    @server.tool(annotations=READ_ONLY)
    async def get_sync_status() -> CallToolResult:
        """Check the linked rider's existing sync status, revision and whether Strava needs reconnecting."""
        return await read("sync_status")
