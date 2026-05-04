import asyncio
import logging
from datetime import datetime, timedelta, timezone

logger = logging.getLogger(__name__)


async def send_match_reminders():
    try:
        from sqlalchemy import select, and_
        from app.models.match import Match, MatchParticipant
        from app.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            from app.services.notify_service import notify
            now = datetime.now(timezone.utc)
            window_start = now + timedelta(minutes=14)
            window_end = now + timedelta(minutes=31)

            result = await db.execute(
                select(Match).where(
                    and_(
                        Match.status == "upcoming",
                        Match.reminder_sent_at.is_(None),
                        Match.start_time >= window_start,
                        Match.start_time <= window_end,
                    )
                )
            )
            upcoming_matches = result.scalars().all()

            for match in upcoming_matches:
                parts_result = await db.execute(
                    select(MatchParticipant.user_id).where(MatchParticipant.match_id == match.id)
                )
                participant_ids = parts_result.scalars().all()

                try:
                    start = match.start_time.replace(tzinfo=timezone.utc) if match.start_time.tzinfo is None else match.start_time
                    minutes_left = round((start - now).total_seconds() / 60)
                except Exception:
                    minutes_left = 15

                msg = f"⏰ {match.game} match ({match.code}) starts in ~{minutes_left} minutes! Get ready."
                for user_id in participant_ids:
                    try:
                        await notify(db, user_id, "match_reminder", msg, f"/matches/{match.id}")
                    except Exception:
                        pass

                match.reminder_sent_at = now
                await db.commit()

                if participant_ids:
                    logger.info(f"Match reminder sent: match_id={match.id}, recipients={len(participant_ids)}")

    except Exception as e:
        logger.warning(f"Match reminder job failed: {e}")


async def cleanup_old_messages():
    try:
        from sqlalchemy import select, and_, delete
        from app.models.group import Group, GroupMessage
        from app.database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            result = await db.execute(select(Group))
            groups = result.scalars().all()
            total_deleted = 0

            for group in groups:
                cutoff = datetime.now(timezone.utc) - timedelta(days=group.message_retention_days)
                del_result = await db.execute(
                    delete(GroupMessage).where(
                        and_(
                            GroupMessage.group_id == group.id,
                            GroupMessage.created_at < cutoff,
                        )
                    ).returning(GroupMessage.id)
                )
                rows = del_result.fetchall()
                total_deleted += len(rows)

            await db.commit()
            if total_deleted > 0:
                logger.info(f"Cleaned up {total_deleted} expired group messages")

    except Exception as e:
        logger.warning(f"Message cleanup failed: {e}")


class _Scheduler:
    def __init__(self):
        self._tasks: list[asyncio.Task] = []

    def start(self):
        self._tasks.append(asyncio.create_task(self._reminder_loop()))
        self._tasks.append(asyncio.create_task(self._cleanup_loop()))
        return self

    async def _reminder_loop(self):
        while True:
            await send_match_reminders()
            await asyncio.sleep(5 * 60)

    async def _cleanup_loop(self):
        while True:
            await cleanup_old_messages()
            await asyncio.sleep(6 * 60 * 60)

    def shutdown(self, wait: bool = True):
        for t in self._tasks:
            t.cancel()


def start_scheduler() -> _Scheduler:
    return _Scheduler().start()
