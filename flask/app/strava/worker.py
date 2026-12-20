"""Expose bounded durable work to Zappa scheduling and Docker."""

from time import monotonic, sleep

import click
from flask import current_app
from flask.cli import with_appcontext

from app.models import db
from app.models.activity_work import ActivitySnapshotWork, ActivitySyncJob
from app.shared_activities import snapshot

from . import dispatch, snapshots, synchronisation


def run_batch(*, user_id: int | None = None) -> None:
    """Drain a bounded number of steps within a scheduled invocation."""
    started = monotonic()
    for _ in range(8):
        synced = synchronisation.process_one(
            current_app.config.get("STRAVA_CLIENT_ID"),
            current_app.config.get("STRAVA_CLIENT_SECRET"),
            user_id=user_id,
        )
        # Give snapshots a chance even when history continuously has work.
        published = snapshots.process_one(user_id=user_id) if monotonic() - started < 25 else False
        if not (synced or published) or monotonic() - started >= 25:
            break


def tick(event=None, context=None) -> None:
    """Continue an account’s queued work from a one-off Scheduler event."""
    from app import application

    owner = (event or {}).get("sync_owner")
    if type(owner) is not int or owner < 1:
        return
    with application.app_context():
        run_batch(user_id=owner)
        db.session.remove()
        sync = db.session.get(ActivitySyncJob, owner)
        work = db.session.get(ActivitySnapshotWork, owner) if snapshot.storage_configured() else None
        due = []
        if sync and sync.status in synchronisation.ACTIVE:
            due.append(sync.next_attempt)
        if work and work.generation > work.published:
            due.append(work.next_attempt)
        db.session.rollback()
        if due:
            dispatch.schedule_account(owner, min(due))


@click.command("activities-worker")
@click.option("--watch", is_flag=True)
@with_appcontext
def worker_command(watch: bool) -> None:
    """Process durable jobs once or watch the local database for work."""
    while True:
        try:
            run_batch()
        except Exception as error:
            db.session.rollback()
            if not watch:
                raise
            current_app.logger.error("activity_worker_failed error=%s", type(error).__name__)
        finally:
            db.session.remove()
        if not watch:
            return
        sleep(2)


@click.command("seed-activity-snapshot")
@click.argument("user_id", type=int)
@with_appcontext
def seed_command(user_id: int) -> None:
    """Seed one private snapshot before enabling the new UI."""
    try:
        published = snapshots.seed(user_id)
    except (RuntimeError, ValueError) as error:
        raise click.ClickException(str(error)) from error
    if not published:
        raise click.ClickException("Snapshot publication failed or is already in progress.")
    click.echo("Activity snapshot verified.")
