from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from app.database import get_db
from app.models.user import User, Referral
from app.core.auth import get_current_user

router = APIRouter()


@router.post("/referral/apply")
async def apply_referral(
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if user.role != "player":
        raise HTTPException(403, detail={"error": "Only players can use referral codes"})

    existing = await db.execute(select(Referral).where(Referral.referred_id == user.id))
    if existing.scalar_one_or_none():
        raise HTTPException(400, detail={"error": "You have already used a referral code"})

    code = (body.get("code") or "").strip()
    if not code:
        raise HTTPException(400, detail={"error": "Referral code is required"})

    from sqlalchemy import func as f
    result = await db.execute(select(User).where(func.lower(User.referral_code) == code.lower()))
    referrer = result.scalar_one_or_none()

    if not referrer:
        raise HTTPException(404, detail={"error": "Invalid referral code"})
    if referrer.id == user.id:
        raise HTTPException(400, detail={"error": "You cannot use your own referral code"})

    referral = Referral(referrer_id=referrer.id, referred_id=user.id)
    db.add(referral)
    await db.commit()
    return {"success": True, "message": "Referral code applied! Play 5 paid matches to unlock your bonus."}


@router.get("/referral/stats")
async def get_referral_stats(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Referral).where(Referral.referrer_id == user.id))
    referrals = result.scalars().all()
    total = len(referrals)
    completed = sum(1 for r in referrals if r.completed)
    pending = total - completed

    my_ref = await db.execute(select(Referral).where(Referral.referred_id == user.id))
    my_referral = my_ref.scalar_one_or_none()
    used_code = my_referral is not None
    my_referral_completed = my_referral.completed if my_referral else False

    from datetime import date
    today = date.today().isoformat()
    bonus_active = bool(user.referral_bonus_until and user.referral_bonus_until >= today)

    return {
        "myCode": user.referral_code,
        "totalReferrals": total,
        "completedReferrals": completed,
        "pendingReferrals": pending,
        "usedCode": used_code,
        "myReferralCompleted": my_referral_completed,
        "bonusActive": bonus_active,
        "bonusUntil": user.referral_bonus_until,
        "paidMatchesPlayed": user.paid_matches_played or 0,
    }
