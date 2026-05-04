from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, delete
from app.database import get_db
from app.models.user import User
from app.models.social import PushSubscription, Notification
from app.core.auth import get_current_user
from app.config import settings

router = APIRouter()


@router.get("/push/vapid-key")
async def get_vapid_key():
    key = settings.VAPID_PUBLIC_KEY
    if not key:
        raise HTTPException(500, detail={"error": "Push notifications not configured"})
    return {"publicKey": key}


@router.post("/push/subscribe")
async def subscribe_push(
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    subscription = body.get("subscription")
    if not subscription or not subscription.get("endpoint"):
        raise HTTPException(400, detail={"error": "Invalid subscription"})

    endpoint = subscription["endpoint"]
    result = await db.execute(select(PushSubscription).where(PushSubscription.endpoint == endpoint))
    existing = result.scalar_one_or_none()

    if existing:
        existing.user_id = user.id
        existing.subscription = subscription
    else:
        sub = PushSubscription(user_id=user.id, endpoint=endpoint, subscription=subscription)
        db.add(sub)

    await db.commit()
    return {"success": True}


@router.delete("/push/unsubscribe")
async def unsubscribe_push(
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    endpoint = body.get("endpoint")
    if endpoint:
        await db.execute(
            delete(PushSubscription).where(
                and_(PushSubscription.user_id == user.id, PushSubscription.endpoint == endpoint)
            )
        )
    else:
        await db.execute(delete(PushSubscription).where(PushSubscription.user_id == user.id))
    await db.commit()
    return {"success": True}


@router.post("/notifications/read-all")
async def read_all_notifications(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import update
    await db.execute(
        update(Notification).where(Notification.user_id == user.id).values(read=True)
    )
    await db.commit()
    return {"success": True}


@router.delete("/notifications/clear-all")
async def clear_all_notifications(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(delete(Notification).where(Notification.user_id == user.id))
    await db.commit()
    return {"success": True}
