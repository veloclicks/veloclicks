"""Schedule work for a single account only when a sync has work to do."""

from datetime import datetime, timedelta, timezone
import json
import os

from botocore.exceptions import BotoCoreError, ClientError


class DispatchUnavailable(RuntimeError):
    """The durable job remains available for the next trigger."""


def schedule_account(user_id: int, due: datetime) -> None:
    """Use one-off Scheduler invocations, coalesced by account and UTC minute."""
    group = os.getenv("ACTIVITY_SYNC_SCHEDULE_GROUP")
    if not group:
        return  # Local CLI and Docker use their existing worker.

    import boto3

    now = datetime.now(timezone.utc)
    due = due.replace(tzinfo=timezone.utc)
    earliest = max(due, now + timedelta(seconds=10))
    # Scheduler has minute precision. Round up so retries never run early.
    run_at = (earliest + timedelta(minutes=1)).replace(second=0, microsecond=0)
    name = f"sync-{user_id}-{run_at:%Y%m%d%H%M}"
    try:
        boto3.client("scheduler").create_schedule(
            GroupName=group,
            Name=name,
            ScheduleExpression=f"at({run_at:%Y-%m-%dT%H:%M:%S})",
            FlexibleTimeWindow={"Mode": "OFF"},
            ActionAfterCompletion="DELETE",
            Target={
                "Arn": os.environ["ACTIVITY_SYNC_FUNCTION_ARN"],
                "RoleArn": os.environ["ACTIVITY_SYNC_SCHEDULE_ROLE_ARN"],
                "Input": json.dumps({"command": "app.strava.worker.tick", "sync_owner": user_id}),
                "RetryPolicy": {"MaximumEventAgeInSeconds": 3600, "MaximumRetryAttempts": 4},
            },
        )
    except ClientError as error:
        if error.response["Error"]["Code"] != "ConflictException":
            raise DispatchUnavailable() from error
    except BotoCoreError as error:
        raise DispatchUnavailable() from error
