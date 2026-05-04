import random
import string
import time
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_db
from app.models.user import User, Referral
from app.core.auth import get_current_user, create_token
from app.core.security import hash_password, verify_password
from app.services.email_service import send_otp_email
from app.config import settings

router = APIRouter()

_otp_store: dict[str, dict] = {}
MAX_ATTEMPTS = 3
OTP_EXPIRY = 600


def _gen_otp() -> str:
    return "".join(random.choices(string.digits, k=6))


def _otp_key(purpose: str, email: str) -> str:
    return f"{purpose}:{email.lower()}"


def _store_otp(key: str, otp: str):
    _otp_store[key] = {"otp": otp, "attempts": 0, "created_at": time.time()}


def _verify_otp(key: str, otp: str) -> bool:
    entry = _otp_store.get(key)
    if not entry:
        return False
    if time.time() - entry["created_at"] > OTP_EXPIRY:
        _otp_store.pop(key, None)
        return False
    entry["attempts"] += 1
    if entry["attempts"] > MAX_ATTEMPTS:
        _otp_store.pop(key, None)
        return False
    if entry["otp"] != otp:
        return False
    _otp_store.pop(key, None)
    return True


def _serialize_user(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "handle": user.handle,
        "avatar": user.avatar or "🔥",
        "game": user.game,
        "gameUid": user.game_uid,
        "role": user.role,
        "balance": str(user.balance or "0.00"),
        "silverCoins": user.silver_coins or 0,
        "lastLoginDate": user.last_login_date,
        "loginStreak": user.login_streak or 0,
        "maxStreak": user.max_streak or 0,
        "paidMatchesPlayed": user.paid_matches_played or 0,
        "status": user.status,
        "profileSetup": user.profile_setup or False,
        "recommended": user.recommended or False,
        "followersCount": user.followers_count or 0,
        "followingCount": user.following_count or 0,
        "instagram": user.instagram,
        "discord": user.discord,
        "x": user.x,
        "youtube": user.youtube,
        "twitch": user.twitch,
        "referralCode": user.referral_code,
        "referralBonusUntil": user.referral_bonus_until,
        "dailyTaskDate": user.daily_task_date,
        "dailyWins": user.daily_wins or 0,
        "dailyPaidMatches": user.daily_paid_matches or 0,
        "tournamentWins": user.tournament_wins or 0,
        "dailyTournamentWins": user.daily_tournament_wins or 0,
        "dailyInviteShared": user.daily_invite_shared or 0,
        "equippedFrame": user.equipped_frame,
        "equippedBadge": user.equipped_badge,
        "equippedHandleColor": user.equipped_handle_color,
        "isEsportsPlayer": user.is_esports_player or False,
        "gameIgn": user.game_ign,
        "isGameVerified": user.is_game_verified or False,
        "verificationCode": user.verification_code,
        "trustScore": user.trust_score or 500,
        "trustTier": user.trust_tier or "Trusted",
        "hostRatingAvg": str(user.host_rating_avg or "0.00"),
        "hostRatingCount": user.host_rating_count or 0,
        "hostBadge": user.host_badge or "New Host",
        "bio": user.bio,
        "ingameRole": user.ingame_role,
        "profileAnimation": user.profile_animation,
        "profileColor": user.profile_color,
        "state": user.state,
        "city": user.city,
        "isLFT": user.is_lft or False,
        "lftRole": user.lft_role,
        "elo": user.elo or 1000,
        "eloTier": user.elo_tier or "Bronze",
        "earlyBird": user.early_bird or False,
        "createdAt": user.created_at.isoformat() if user.created_at else None,
    }


def _apply_login_bonus(user: User) -> bool:
    from datetime import date
    today_str = date.today().isoformat()
    if user.last_login_date == today_str:
        return False
    user.silver_coins = (user.silver_coins or 0) + 10
    user.last_login_date = today_str
    return True


@router.post("/auth/send-register-otp")
async def send_register_otp(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    body = await request.json()
    email = (body.get("email") or "").strip().lower()
    if not email:
        raise HTTPException(400, detail={"error": "Email required"})

    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none():
        raise HTTPException(409, detail={"error": "Email already registered"})

    key = _otp_key("register", email)
    entry = _otp_store.get(key)
    if entry and time.time() - entry["created_at"] < OTP_EXPIRY:
        remaining = int(OTP_EXPIRY - (time.time() - entry["created_at"]))
        raise HTTPException(429, detail={"error": f"OTP already sent. Wait {remaining} seconds before requesting again."})

    otp = _gen_otp()
    _store_otp(key, otp)

    try:
        await send_otp_email(email, otp, "register")
    except Exception as e:
        _otp_store.pop(key, None)
        raise HTTPException(500, detail={"error": "Failed to send OTP email"})

    return {"success": True, "message": "OTP sent to your email"}


@router.post("/auth/verify-register-otp")
async def verify_register_otp(request: Request):
    body = await request.json()
    email = (body.get("email") or "").strip().lower()
    otp = (body.get("otp") or "").strip()
    if not email or not otp:
        raise HTTPException(400, detail={"error": "Email and OTP required"})

    key = _otp_key("register", email)
    entry = _otp_store.get(key)
    if not entry:
        raise HTTPException(400, detail={"error": "No OTP found. Request a new one."})
    if time.time() - entry["created_at"] > OTP_EXPIRY:
        _otp_store.pop(key, None)
        raise HTTPException(400, detail={"error": "OTP has expired"})
    if entry["otp"] != otp:
        entry["attempts"] = entry.get("attempts", 0) + 1
        if entry["attempts"] >= MAX_ATTEMPTS:
            _otp_store.pop(key, None)
            raise HTTPException(400, detail={"error": "Too many invalid attempts. Request a new OTP."})
        remaining = MAX_ATTEMPTS - entry["attempts"]
        raise HTTPException(400, detail={"error": f"Invalid OTP. {remaining} attempt(s) remaining."})

    return {"success": True, "message": "OTP verified"}


@router.post("/auth/register")
async def register(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    body = await request.json()
    email = (body.get("email") or "").strip().lower()
    otp = (body.get("otp") or "").strip()
    password = body.get("password") or ""
    referral_code = (body.get("referralCode") or "").strip()

    if not email or not otp or not password:
        raise HTTPException(400, detail={"error": "Email, OTP, and password required"})

    key = _otp_key("register", email)
    if not _verify_otp(key, otp):
        raise HTTPException(400, detail={"error": "Invalid or expired OTP"})

    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none():
        raise HTTPException(409, detail={"error": "Email already registered"})

    user = User(
        email=email,
        password=hash_password(password),
        status="active",
    )
    db.add(user)
    await db.flush()

    if referral_code:
        result = await db.execute(select(User).where(User.referral_code == referral_code))
        referrer = result.scalar_one_or_none()
        if referrer and referrer.id != user.id:
            referral = Referral(referrer_id=referrer.id, referred_id=user.id)
            db.add(referral)

    await db.commit()
    await db.refresh(user)

    token = create_token(user.id, user.role)
    return {"token": token, "user": _serialize_user(user)}


@router.post("/auth/login")
async def login(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    body = await request.json()
    email = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""

    if not email or not password:
        raise HTTPException(400, detail={"error": "Email and password required"})

    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if not user or not user.password:
        raise HTTPException(401, detail={"error": "Invalid credentials"})

    if not verify_password(password, user.password):
        raise HTTPException(401, detail={"error": "Invalid credentials"})

    if user.status == "banned":
        raise HTTPException(403, detail={"error": "Your account has been banned"})

    _apply_login_bonus(user)
    await db.commit()
    await db.refresh(user)

    token = create_token(user.id, user.role)
    return {"token": token, "user": _serialize_user(user)}


@router.post("/auth/forgot-password")
async def forgot_password(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    body = await request.json()
    email = (body.get("email") or "").strip().lower()
    if not email:
        raise HTTPException(400, detail={"error": "Email required"})

    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if not user:
        return {"success": True, "message": "If that email exists, an OTP was sent"}

    key = _otp_key("reset", email)
    entry = _otp_store.get(key)
    if entry and time.time() - entry["created_at"] < OTP_EXPIRY:
        remaining = int(OTP_EXPIRY - (time.time() - entry["created_at"]))
        raise HTTPException(429, detail={"error": f"OTP already sent. Wait {remaining} seconds."})

    otp = _gen_otp()
    _store_otp(key, otp)

    try:
        await send_otp_email(email, otp, "reset")
    except Exception:
        _otp_store.pop(key, None)
        raise HTTPException(500, detail={"error": "Failed to send OTP"})

    return {"success": True, "message": "OTP sent to your email"}


@router.post("/auth/reset-password")
async def reset_password(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    body = await request.json()
    email = (body.get("email") or "").strip().lower()
    otp = (body.get("otp") or "").strip()
    password = body.get("password") or ""

    if not email or not otp or not password:
        raise HTTPException(400, detail={"error": "Email, OTP, and new password required"})

    key = _otp_key("reset", email)
    if not _verify_otp(key, otp):
        raise HTTPException(400, detail={"error": "Invalid or expired OTP"})

    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(404, detail={"error": "User not found"})

    user.password = hash_password(password)
    await db.commit()
    return {"success": True, "message": "Password reset successfully"}


@router.get("/auth/me")
async def get_me(
    user: User = Depends(get_current_user),
):
    return _serialize_user(user)


@router.get("/auth/google")
async def google_oauth_start(request: Request):
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        raise HTTPException(503, detail={"error": "Google OAuth not configured"})

    from urllib.parse import urlencode
    redirect_uri = f"{settings.APP_URL}/api/auth/google/callback"
    params = urlencode({
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "access_type": "offline",
    })
    from fastapi.responses import RedirectResponse
    return RedirectResponse(f"https://accounts.google.com/o/oauth2/v2/auth?{params}")


@router.get("/auth/google/callback")
async def google_oauth_callback(
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    code = request.query_params.get("code")
    if not code:
        raise HTTPException(400, detail={"error": "No code provided"})

    try:
        import httpx
        redirect_uri = f"{settings.APP_URL}/api/auth/google/callback"
        async with httpx.AsyncClient() as client:
            token_resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings.GOOGLE_CLIENT_ID,
                    "client_secret": settings.GOOGLE_CLIENT_SECRET,
                    "redirect_uri": redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            tokens = token_resp.json()
            access_token = tokens.get("access_token")
            if not access_token:
                raise HTTPException(400, detail={"error": "Failed to get access token"})

            userinfo_resp = await client.get(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            userinfo = userinfo_resp.json()

        google_id = userinfo.get("sub")
        email = userinfo.get("email", "").lower()
        name = userinfo.get("name")
        avatar_url = userinfo.get("picture")

        result = await db.execute(select(User).where(User.google_id == google_id))
        user = result.scalar_one_or_none()

        if not user:
            result = await db.execute(select(User).where(User.email == email))
            user = result.scalar_one_or_none()
            if user:
                user.google_id = google_id
            else:
                user = User(
                    email=email,
                    google_id=google_id,
                    name=name,
                    avatar=avatar_url or "🔥",
                    status="active",
                )
                db.add(user)
                await db.flush()

        _apply_login_bonus(user)
        await db.commit()
        await db.refresh(user)

        token = create_token(user.id, user.role)
        frontend_url = settings.APP_URL or ""
        from fastapi.responses import RedirectResponse
        return RedirectResponse(f"{frontend_url}/?token={token}")

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(500, detail={"error": "Google OAuth failed"})
