import logging
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

logger = logging.getLogger(__name__)


async def notify(db: AsyncSession, user_id: int, type: str, message: str, url: str = "/notifications"):
    from app.models.social import Notification, PushSubscription
    from app.websocket.manager import sio

    notif = Notification(user_id=user_id, type=type, message=message)
    db.add(notif)
    await db.commit()
    await db.refresh(notif)

    try:
        await sio.emit("notification:new", {
            "id": notif.id,
            "type": type,
            "message": message,
            "url": url,
            "read": False,
            "createdAt": notif.created_at.isoformat() if notif.created_at else None,
        }, room=f"user-{user_id}")
    except Exception as e:
        logger.warning(f"Socket emit failed: {e}")

    try:
        result = await db.execute(
            select(PushSubscription).where(PushSubscription.user_id == user_id)
        )
        subs = result.scalars().all()
        if subs:
            await _send_web_push(subs, message, url)
    except Exception as e:
        logger.warning(f"Push notification failed: {e}")

    return notif


async def _send_web_push(subs, message: str, url: str):
    from app.config import settings
    if not settings.VAPID_PRIVATE_KEY or not settings.VAPID_PUBLIC_KEY:
        return

    try:
        from pywebpush import webpush, WebPushException
        import json

        for sub in subs:
            try:
                sub_data = sub.subscription
                if isinstance(sub_data, str):
                    sub_data = json.loads(sub_data)

                webpush(
                    subscription_info=sub_data,
                    data=json.dumps({"title": "TournaX", "body": message, "url": url}),
                    vapid_private_key=settings.VAPID_PRIVATE_KEY,
                    vapid_claims={"sub": settings.VAPID_EMAIL},
                )
            except WebPushException as e:
                if e.response and e.response.status_code in (404, 410):
                    pass
                else:
                    logger.warning(f"WebPush failed: {e}")
    except ImportError:
        pass
