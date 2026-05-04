import json
import random
import string
from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, delete, text, func, or_, update
from app.database import get_db
from app.models.user import User, Follow, HostRating, HostReview, TrustScoreEvent
from app.models.match import (
    Match, MatchParticipant, MatchPlayer, MatchEscrowTransaction,
    TournamentBracket,
)
from app.models.wallet import HostEarning, PlatformEarning
from app.models.group import Group, GroupMember
from app.core.auth import get_current_user
from app.services.notify_service import notify
from app.services.elo_service import calc_elo_change, get_tier_from_elo, get_trust_tier

router = APIRouter()


def generate_code() -> str:
    chars = string.ascii_uppercase + string.digits
    return "TX" + "".join(random.choices(chars, k=6))


def get_host_badge(matches_hosted: int, avg_rating: float) -> str:
    if matches_hosted < 5:
        return "New Host"
    if avg_rating < 3:
        return "Flagged Host"
    if matches_hosted >= 50 and avg_rating >= 4.8:
        return "Elite Organizer"
    if matches_hosted >= 20 and avg_rating >= 4.5:
        return "Trusted Organizer"
    if matches_hosted >= 5 and avg_rating >= 4:
        return "Verified Organizer"
    return "New Host"


async def add_trust_score_event(
    db: AsyncSession,
    user_id: int,
    event_type: str,
    point_change: int,
    reason: str,
    match_id: Optional[int] = None,
):
    result = await db.execute(select(User.trust_score).where(User.id == user_id))
    row = result.fetchone()
    current = int(row[0] or 500) if row else 500
    next_score = max(0, min(1000, current + point_change))
    await db.execute(
        text("UPDATE users SET trust_score = :score, trust_tier = :tier WHERE id = :uid"),
        {"score": next_score, "tier": get_trust_tier(next_score), "uid": user_id},
    )
    db.add(TrustScoreEvent(
        user_id=user_id, event_type=event_type, point_change=point_change,
        reason=reason, match_id=match_id,
    ))


async def recompute_host_rating(db: AsyncSession, host_id: int):
    ratings_result = await db.execute(select(HostRating).where(HostRating.host_id == host_id))
    ratings = ratings_result.scalars().all()
    avg_rating = (sum(r.overall_rating for r in ratings) / len(ratings)) if ratings else 0.0
    hosted_result = await db.execute(
        select(func.count()).where(and_(Match.host_id == host_id, Match.status == "completed"))
    )
    hosted_count = hosted_result.scalar() or 0
    badge = get_host_badge(hosted_count, avg_rating)
    await db.execute(
        text("UPDATE users SET host_rating_avg = :avg, host_rating_count = :cnt, host_badge = :badge WHERE id = :uid"),
        {"avg": round(avg_rating, 2), "cnt": len(ratings), "badge": badge, "uid": host_id},
    )


async def serialize_match(match: Match, user_id: Optional[int], db: AsyncSession) -> dict:
    host_result = await db.execute(select(User).where(User.id == match.host_id))
    host = host_result.scalar_one_or_none()

    is_following_host = False
    is_joined = False
    has_reviewed = False

    if user_id:
        follow_result = await db.execute(
            select(Follow).where(and_(Follow.follower_id == user_id, Follow.following_id == match.host_id))
        )
        is_following_host = follow_result.scalar_one_or_none() is not None

        part_result = await db.execute(
            select(MatchParticipant).where(
                and_(MatchParticipant.match_id == match.id, MatchParticipant.user_id == user_id)
            )
        )
        is_joined = part_result.scalar_one_or_none() is not None

        if match.status == "completed" and is_joined:
            review_result = await db.execute(
                select(HostReview).where(
                    and_(HostReview.match_id == match.id, HostReview.reviewer_id == user_id)
                )
            )
            has_reviewed = review_result.scalar_one_or_none() is not None

    entry_fee = float(match.entry_fee or 0)
    showcase_prize_pool = float(match.showcase_prize_pool or 0)
    host_contribution = float(match.host_contribution or 0)
    host_stake = float(match.host_stake or 0)
    host_commission_percent = float(match.host_commission_percent or 10)
    escrow_balance = float(match.escrow_balance or 0)

    entry_fee_pool = match.filled_slots * entry_fee
    host_pct = host_commission_percent / 100
    platform_pct = 0.05
    winners_pct = max(0.0, 1 - host_pct - platform_pct)
    live_prize_pool = entry_fee_pool * winners_pct + host_contribution
    host_cut = entry_fee_pool * host_pct
    platform_cut = entry_fee_pool * platform_pct
    total_pool = entry_fee_pool + host_contribution

    rating_result = await db.execute(
        select(func.avg(HostReview.rating), func.count()).where(HostReview.host_id == match.host_id)
    )
    rating_row = rating_result.fetchone()
    host_rating_from_reviews = float(rating_row[0]) if rating_row and rating_row[0] else None
    host_review_count = int(rating_row[1]) if rating_row and rating_row[1] else 0

    reward_distribution = None
    if match.reward_distribution:
        try:
            reward_distribution = json.loads(match.reward_distribution)
        except Exception:
            pass

    result_screenshot_urls: list = []
    if match.result_screenshot_urls:
        try:
            result_screenshot_urls = json.loads(match.result_screenshot_urls)
        except Exception:
            pass

    custom_rules: list = []
    if match.custom_rules:
        try:
            custom_rules = json.loads(match.custom_rules)
        except Exception:
            pass

    serialized = {
        "id": match.id, "code": match.code, "game": match.game, "mode": match.mode,
        "category": match.category, "map": match.map,
        "isEsportsOnly": match.is_esports_only or False,
        "teamSize": match.team_size, "entryFee": entry_fee,
        "showcasePrizePool": showcase_prize_pool,
        "hostContribution": host_contribution,
        "hostStake": host_stake,
        "hostCommissionPercent": host_commission_percent,
        "escrowBalance": escrow_balance,
        "escrowStatus": match.escrow_status or "pending",
        "prizeDistributedAt": match.prize_distributed_at.isoformat() if match.prize_distributed_at else None,
        "minTrustScore": match.min_trust_score or 0,
        "livePrizePool": live_prize_pool,
        "hostCut": host_cut,
        "platformCut": platform_cut,
        "totalPool": total_pool,
        "winnersPercent": round(winners_pct * 100),
        "hostPercent": round(host_pct * 100),
        "startTime": match.start_time.isoformat() if match.start_time else None,
        "status": match.status,
        "slots": match.slots,
        "filledSlots": match.filled_slots,
        "hostId": match.host_id,
        "hostHandle": host.handle if host else "@host",
        "hostName": host.name if host else "Host",
        "hostAvatar": host.avatar if host else "🛡️",
        "hostFollowers": host.followers_count if host else 0,
        "hostRating": (float(host.host_rating_avg) if host and host.host_rating_count else host_rating_from_reviews),
        "hostReviewCount": (host.host_rating_count if host else host_review_count),
        "hostBadge": host.host_badge if host else "New Host",
        "isFollowingHost": is_following_host,
        "isRecommended": not is_following_host and bool(host and host.recommended),
        "isJoined": is_joined,
        "roomReleased": match.room_released,
        "description": match.description,
        "thumbnailImage": match.thumbnail_image,
        "hasReviewed": has_reviewed,
        "rewardDistribution": reward_distribution,
        "resultScreenshotUrls": result_screenshot_urls,
        "screenshotUploadedAt": match.screenshot_uploaded_at.isoformat() if match.screenshot_uploaded_at else None,
        "streamLink": match.stream_link,
        "customRules": custom_rules,
        "groupId": match.group_id,
    }

    if is_joined and match.room_released:
        serialized["roomId"] = match.room_id
        serialized["roomPassword"] = match.room_password

    return serialized


@router.get("/matches")
async def list_matches(
    search: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    game: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    teamSize: Optional[int] = Query(None),
    map: Optional[str] = Query(None),
    paid: Optional[str] = Query(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conditions = []

    if status and status != "all":
        conditions.append(Match.status == status)

    if game:
        conditions.append(Match.game.ilike(f"%{game}%"))
    elif user.game and user.role == "player":
        conditions.append(Match.game.ilike(user.game))

    if category:
        conditions.append(Match.category.ilike(f"%{category}%"))
    if teamSize:
        conditions.append(Match.team_size == teamSize)
    if map:
        conditions.append(Match.map.ilike(f"%{map}%"))

    if paid == "free":
        conditions.append(Match.entry_fee == "0")
    elif paid == "paid":
        conditions.append(text("CAST(entry_fee AS NUMERIC) > 0"))

    if search:
        conditions.append(or_(
            Match.code.ilike(f"%{search}%"),
            Match.game.ilike(f"%{search}%"),
            Match.mode.ilike(f"%{search}%"),
            Match.category.ilike(f"%{search}%"),
        ))

    if user.role == "player":
        follows_result = await db.execute(
            select(Follow.following_id).where(Follow.follower_id == user.id)
        )
        followed_ids = [row[0] for row in follows_result.fetchall()]

        rec_result = await db.execute(
            select(User.id).where(and_(User.role == "host", User.recommended == True))
        )
        recommended_ids = [row[0] for row in rec_result.fetchall()]

        allowed_ids = list(set(followed_ids + recommended_ids))
        if allowed_ids:
            conditions.append(Match.host_id.in_(allowed_ids))

        if not user.is_esports_player:
            conditions.append(Match.is_esports_only == False)

    query = select(Match).order_by(Match.created_at)
    if conditions:
        query = query.where(and_(*conditions))

    result = await db.execute(query)
    matches = result.scalars().all()
    return [await serialize_match(m, user.id, db) for m in matches]


@router.post("/matches")
async def create_match(
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if user.role not in ("host", "admin"):
        raise HTTPException(403, detail={"error": "Only hosts can create matches"})

    game = body.get("game") or user.game
    mode = body.get("mode")
    start_time_raw = body.get("startTime")
    if not game or not mode or not start_time_raw:
        raise HTTPException(400, detail={"error": "game, mode, and startTime are required"})

    team_size = int(body.get("teamSize", 1))
    slots = int(body.get("slots", 100))
    entry_fee = float(str(body.get("entryFee", 0)))

    if not (1 <= team_size <= 100):
        raise HTTPException(400, detail={"error": "teamSize must be a positive integer"})
    if not (2 <= slots <= 10000):
        raise HTTPException(400, detail={"error": "slots must be between 2 and 10000"})
    if entry_fee < 0:
        raise HTTPException(400, detail={"error": "entryFee must be a non-negative number"})

    start_time = datetime.fromisoformat(str(start_time_raw).replace("Z", "+00:00"))
    if start_time <= datetime.now(timezone.utc):
        raise HTTPException(400, detail={"error": "startTime must be in the future"})

    host_contribution = float(str(body.get("hostContribution", 0)))
    host_stake = float(str(body.get("hostStake", host_contribution)))
    min_trust_score = int(body.get("minTrustScore", 0))

    if host_contribution < 0 or host_stake < 0:
        raise HTTPException(400, detail={"error": "host stake must be a non-negative number"})
    if not (0 <= min_trust_score <= 1000):
        raise HTTPException(400, detail={"error": "minTrustScore must be between 0 and 1000"})

    if host_stake > 0:
        host_balance = float(user.balance or 0)
        if host_balance < host_stake:
            raise HTTPException(400, detail={"error": f"Insufficient balance. You have {int(host_balance)} GC but tried to stake {host_stake} GC."})

    reward_distribution = body.get("rewardDistribution")
    custom_rules = body.get("customRules")

    code = generate_code()

    if host_stake > 0:
        deduct = await db.execute(
            text("UPDATE users SET balance = balance - :amt WHERE id = :uid AND balance >= :amt RETURNING id"),
            {"amt": host_stake, "uid": user.id},
        )
        if not deduct.fetchone():
            raise HTTPException(400, detail={"error": "Insufficient balance"})

    match = Match(
        code=code, game=game, mode=mode, team_size=team_size,
        entry_fee=str(entry_fee), slots=slots, host_id=user.id,
        start_time=start_time, status="upcoming", filled_slots=0,
        showcase_prize_pool=str(float(str(body.get("showcasePrizePool", 0)))),
        host_contribution=str(host_contribution),
        host_stake=str(host_stake),
        escrow_balance=str(host_stake),
        host_commission_percent="10",
        escrow_status="locked" if host_stake > 0 else "pending",
        min_trust_score=min_trust_score,
        room_released=False,
        description=str(body["description"]).strip() if body.get("description") else None,
        thumbnail_image=str(body["thumbnailImage"]).strip() if body.get("thumbnailImage") else None,
        category=str(body["category"]).strip() if body.get("category") else None,
        map=str(body["map"]).strip() if body.get("map") else None,
        reward_distribution=json.dumps(reward_distribution) if reward_distribution else None,
        is_esports_only=bool(body.get("isEsportsOnly", False)),
        stream_link=str(body["streamLink"]).strip() if body.get("streamLink") else None,
        custom_rules=json.dumps(custom_rules) if custom_rules and isinstance(custom_rules, list) and custom_rules else None,
    )
    db.add(match)
    await db.flush()

    if host_stake > 0:
        db.add(MatchEscrowTransaction(
            match_id=match.id, user_id=user.id, type="host_stake", amount=str(host_stake)
        ))

    try:
        group = Group(
            name=f"Match {code}", avatar="🎮", type="match",
            created_by=user.id, max_members=slots + 1,
            message_retention_days=3, is_public=False,
        )
        db.add(group)
        await db.flush()
        db.add(GroupMember(group_id=group.id, user_id=user.id))
        match.group_id = group.id
    except Exception:
        pass

    await db.commit()
    await db.refresh(match)

    serialized = await serialize_match(match, user.id, db)

    try:
        from app.websocket.manager import sio
        await sio.emit("match:new", {"id": match.id})
    except Exception:
        pass

    followers_result = await db.execute(
        select(Follow.follower_id).where(Follow.following_id == user.id)
    )
    host_name = user.name or f"@{user.handle}"
    fee_text = f"Entry: {int(entry_fee)} GC" if entry_fee > 0 else "Free Entry"
    prize = serialized.get("showcasePrizePool", 0)
    notif_msg = f"🎮 {host_name} ne ek naya match banaya! {game} · {fee_text} · Prize: {int(float(prize))} GC"
    for row in followers_result.fetchall():
        try:
            await notify(db, row[0], "host_match_new", notif_msg, f"/matches/{match.id}")
        except Exception:
            pass

    return serialized


@router.get("/matches/{match_id}")
async def get_match(
    match_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Match).where(Match.id == match_id))
    match = result.scalar_one_or_none()
    if not match:
        raise HTTPException(404, detail={"error": "Match not found"})

    serialized = await serialize_match(match, user.id, db)
    if match.host_id == user.id or user.role == "admin":
        serialized["roomId"] = match.room_id
        serialized["roomPassword"] = match.room_password

    return serialized


@router.delete("/matches/{match_id}")
async def delete_match(
    match_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Match).where(Match.id == match_id))
    match = result.scalar_one_or_none()
    if not match:
        raise HTTPException(404, detail={"error": "Match not found"})
    if match.host_id != user.id and user.role != "admin":
        raise HTTPException(403, detail={"error": "Unauthorized"})
    if match.status == "completed":
        raise HTTPException(400, detail={"error": "Cannot delete a completed match. Rewards have already been distributed."})

    parts_result = await db.execute(
        select(MatchParticipant).where(MatchParticipant.match_id == match_id)
    )
    participants = parts_result.scalars().all()
    fee = float(match.entry_fee or 0) * (match.team_size or 1)

    for p in participants:
        if fee > 0:
            await db.execute(
                text("UPDATE users SET balance = balance + :fee WHERE id = :uid"),
                {"fee": fee, "uid": p.user_id},
            )
            db.add(MatchEscrowTransaction(match_id=match_id, user_id=p.user_id, type="refund", amount=str(fee)))

    host_stake = float(match.host_stake or 0)
    if host_stake > 0:
        await db.execute(
            text("UPDATE users SET balance = balance + :amt WHERE id = :uid"),
            {"amt": host_stake, "uid": match.host_id},
        )
        db.add(MatchEscrowTransaction(match_id=match_id, user_id=match.host_id, type="refund", amount=str(host_stake)))

    part_ids = [p.id for p in participants]
    if part_ids:
        await db.execute(delete(MatchPlayer).where(MatchPlayer.participant_id.in_(part_ids)))
    await db.execute(delete(MatchParticipant).where(MatchParticipant.match_id == match_id))
    await db.delete(match)
    await db.commit()

    try:
        from app.websocket.manager import sio
        await sio.emit("match:deleted", {"id": match_id})
    except Exception:
        pass

    return {"success": True, "message": "Match deleted and refunds processed"}


@router.post("/matches/{match_id}/join")
async def join_match(
    match_id: int,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Match).where(Match.id == match_id))
    match = result.scalar_one_or_none()
    if not match:
        raise HTTPException(404, detail={"error": "Match not found"})
    if match.status != "upcoming":
        raise HTTPException(400, detail={"error": "Match is not joinable"})

    min_trust = match.min_trust_score or 0
    user_trust = user.trust_score or 500
    if min_trust > user_trust:
        raise HTTPException(403, detail={"error": f"This match requires {min_trust}+ Trust Score. Your score is {user_trust}."})

    existing_result = await db.execute(
        select(MatchParticipant).where(
            and_(MatchParticipant.match_id == match_id, MatchParticipant.user_id == user.id)
        )
    )
    if existing_result.scalar_one_or_none():
        raise HTTPException(400, detail={"error": "Already joined"})

    players = body.get("players")
    team_name = body.get("teamName")
    team_size = match.team_size or 1

    if team_size > 1:
        if not players or len(players) != team_size:
            raise HTTPException(400, detail={"error": f"Provide exactly {team_size} players to join."})
        if any(not p.get("ign") or not p.get("uid") for p in players):
            raise HTTPException(400, detail={"error": "All players must have an IGN and UID."})

    submitted_uids = (
        [str(p["uid"]).strip() for p in players]
        if players
        else [str(body.get("uid") or user.game_uid or "").strip()]
    )
    submitted_uids = [u for u in submitted_uids if u]

    entry_fee = float(match.entry_fee or 0)
    total_fee = round(entry_fee * (team_size if team_size > 1 else 1), 2)

    if submitted_uids:
        existing_players_result = await db.execute(
            select(MatchPlayer.uid).where(MatchPlayer.match_id == match_id)
        )
        taken_uids = {str(row[0]).strip() for row in existing_players_result.fetchall()}
        dup = next((uid for uid in submitted_uids if uid in taken_uids), None)
        if dup:
            raise HTTPException(400, detail={"error": f'UID "{dup}" is already registered in this match.'})

    if total_fee > 0:
        deduct = await db.execute(
            text("UPDATE users SET balance = balance - :fee WHERE id = :uid AND balance >= :fee RETURNING balance"),
            {"fee": total_fee, "uid": user.id},
        )
        if not deduct.fetchone():
            raise HTTPException(400, detail={"error": "Insufficient balance"})

    slot_result = await db.execute(
        text(
            "UPDATE matches SET filled_slots = filled_slots + :ts, escrow_balance = escrow_balance + :fee "
            "WHERE id = :mid AND filled_slots + :ts <= slots RETURNING filled_slots"
        ),
        {"ts": team_size, "fee": total_fee, "mid": match_id},
    )
    slot_row = slot_result.fetchone()
    if not slot_row:
        raise HTTPException(400, detail={"error": "Match is full"})

    new_filled = slot_row[0]
    team_number = -(-new_filled // team_size)  # ceiling division

    participant = MatchParticipant(match_id=match_id, user_id=user.id, team_name=team_name, team_number=team_number)
    db.add(participant)
    await db.flush()

    player_list = players or [{"ign": user.name or user.email, "uid": user.game_uid or f"user-{user.id}"}]
    for i, pl in enumerate(player_list):
        db.add(MatchPlayer(participant_id=participant.id, match_id=match_id, ign=pl["ign"], uid=pl["uid"], position=i + 1))

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    if total_fee > 0:
        db.add(MatchEscrowTransaction(match_id=match_id, user_id=user.id, type="entry_fee", amount=str(total_fee)))

    await add_trust_score_event(db, user.id, "match_joined", 10, "Joined a tournament match", match_id)

    if total_fee > 0:
        await add_trust_score_event(db, user.id, "match_fee_paid", 30, "Entry fee paid on time", match_id)
        paid_result = await db.execute(
            text("UPDATE users SET paid_matches_played = paid_matches_played + 1 WHERE id = :uid RETURNING paid_matches_played"),
            {"uid": user.id},
        )
        paid_row = paid_result.fetchone()
        new_paid = paid_row[0] if paid_row else 0

        daily_result = await db.execute(
            text("""UPDATE users SET
                daily_paid_matches = CASE WHEN daily_task_date = :today THEN daily_paid_matches + 1 ELSE 1 END,
                daily_wins = CASE WHEN daily_task_date = :today THEN daily_wins ELSE 0 END,
                daily_task_date = :today
                WHERE id = :uid RETURNING daily_paid_matches"""),
            {"today": today, "uid": user.id},
        )
        daily_row = daily_result.fetchone()
        today_paid = daily_row[0] if daily_row else 0
        if today_paid == 3:
            await db.execute(text("UPDATE users SET silver_coins = silver_coins + 10 WHERE id = :uid"), {"uid": user.id})

        if new_paid == 5:
            from app.models.user import Referral
            ref_result = await db.execute(
                select(Referral).where(and_(Referral.referred_id == user.id, Referral.completed == False))
            )
            referral = ref_result.scalar_one_or_none()
            if referral:
                referral.completed = True
                referral.referrer_rewarded = True
                await db.execute(
                    text("UPDATE users SET balance = balance + 3 WHERE id = :uid"), {"uid": referral.referrer_id}
                )
                from datetime import timedelta
                bonus_until = (datetime.now(timezone.utc) + timedelta(days=5)).strftime("%Y-%m-%d")
                await db.execute(
                    text("UPDATE users SET referral_bonus_until = :bu WHERE id = :uid"),
                    {"bu": bonus_until, "uid": user.id},
                )
    else:
        free_result = await db.execute(
            text("""UPDATE users SET
                daily_wins = CASE WHEN daily_task_date = :today THEN daily_wins + 1 ELSE 1 END,
                daily_paid_matches = CASE WHEN daily_task_date = :today THEN daily_paid_matches ELSE 0 END,
                daily_task_date = :today
                WHERE id = :uid RETURNING daily_wins"""),
            {"today": today, "uid": user.id},
        )
        free_row = free_result.fetchone()
        today_free = free_row[0] if free_row else 0
        if today_free == 3:
            await db.execute(text("UPDATE users SET silver_coins = silver_coins + 10 WHERE id = :uid"), {"uid": user.id})

    if match.group_id:
        already_result = await db.execute(
            select(GroupMember).where(and_(GroupMember.group_id == match.group_id, GroupMember.user_id == user.id))
        )
        if not already_result.scalar_one_or_none():
            db.add(GroupMember(group_id=match.group_id, user_id=user.id))

    await db.commit()

    try:
        from app.websocket.manager import sio
        await sio.emit("match:updated", {"id": match_id})
    except Exception:
        pass

    try:
        await notify(db, match.host_id, "match_join", f"A player joined your match {match.code}! 🎮", f"/matches/{match_id}")
    except Exception:
        pass

    return {"success": True, "message": "Joined successfully! Check the Room tab for credentials.", "groupId": match.group_id}


@router.put("/matches/{match_id}/room")
async def update_room(
    match_id: int,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Match).where(Match.id == match_id))
    match = result.scalar_one_or_none()
    if not match:
        raise HTTPException(404, detail={"error": "Match not found"})
    if match.host_id != user.id and user.role != "admin":
        raise HTTPException(403, detail={"error": "Unauthorized"})

    room_id = body.get("roomId")
    room_password = body.get("roomPassword")
    match.room_id = room_id
    match.room_password = room_password
    match.room_released = True
    await db.commit()

    participants_result = await db.execute(
        select(MatchParticipant.user_id).where(MatchParticipant.match_id == match_id)
    )
    match_label = match.code or f"Match #{match_id}"
    pwd_part = f" | Password: {room_password}" if room_password else ""
    notif_msg = f"🎮 Room is ready for \"{match_label}\"! Room ID: {room_id}{pwd_part} — Join now!"
    for row in participants_result.fetchall():
        try:
            await notify(db, row[0], "room_ready", notif_msg, f"/matches/{match_id}")
        except Exception:
            pass

    try:
        from app.websocket.manager import sio
        await sio.emit("match:updated", {"id": match_id})
    except Exception:
        pass

    return {"success": True, "message": "Room credentials updated"}


@router.post("/matches/{match_id}/go-live")
async def go_live(
    match_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Match).where(Match.id == match_id))
    match = result.scalar_one_or_none()
    if not match:
        raise HTTPException(404, detail={"error": "Match not found"})
    if match.host_id != user.id and user.role != "admin":
        raise HTTPException(403, detail={"error": "Unauthorized"})

    await db.execute(
        text("UPDATE matches SET status = 'live', escrow_status = 'locked' WHERE id = :mid"),
        {"mid": match_id},
    )
    await db.commit()

    try:
        from app.websocket.manager import sio
        await sio.emit("match:updated", {"id": match_id})
    except Exception:
        pass

    participants_result = await db.execute(
        select(MatchParticipant.user_id).where(MatchParticipant.match_id == match_id)
    )
    notif_msg = f"Match {match.code} has gone LIVE! 🔴 Get ready to play."
    for row in participants_result.fetchall():
        try:
            await notify(db, row[0], "match_live", notif_msg, f"/matches/{match_id}")
        except Exception:
            pass

    return {"success": True, "message": "Match is now live"}


@router.post("/matches/{match_id}/submit-result")
async def submit_result(
    match_id: int,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Match).where(Match.id == match_id))
    match = result.scalar_one_or_none()
    if not match:
        raise HTTPException(404, detail={"error": "Match not found"})
    if match.host_id != user.id and user.role != "admin":
        raise HTTPException(403, detail={"error": "Unauthorized"})
    if match.status == "completed":
        raise HTTPException(400, detail={"error": "Result already submitted"})

    results = body.get("results", [])
    screenshot_urls = body.get("screenshotUrls", [])

    if not isinstance(results, list) or not results:
        raise HTTPException(400, detail={"error": "Results are required"})
    if any(not isinstance(r.get("reward"), (int, float)) or r["reward"] < 0 for r in results):
        raise HTTPException(400, detail={"error": "All reward values must be non-negative numbers"})

    entry_fee = float(match.entry_fee or 0)
    host_stake = float(match.host_stake or 0)
    escrow_balance = float(match.escrow_balance or 0)
    entry_fee_pool = match.filled_slots * entry_fee
    host_pct = float(match.host_commission_percent or 10) / 100
    platform_pct = 0.05
    max_winners_pool = max(0.0, entry_fee_pool - entry_fee_pool * host_pct - entry_fee_pool * platform_pct)
    host_cut = round(entry_fee_pool * host_pct, 2)
    platform_cut = round(entry_fee_pool * platform_pct, 2)
    total_reward = sum(float(r["reward"]) for r in results)

    if total_reward > max_winners_pool + 0.01:
        raise HTTPException(400, detail={"error": f"Total rewards ({total_reward} GC) exceed the winners pool ({max_winners_pool:.2f} GC)"})
    if total_reward + host_cut + platform_cut + host_stake > escrow_balance + 0.01:
        raise HTTPException(400, detail={"error": "Escrow balance is not enough for this distribution"})

    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    for r in results:
        participant_id = r["participantId"]
        reward = float(r["reward"])
        rank = r.get("rank")
        kills = r.get("kills")

        await db.execute(
            update(MatchParticipant).where(MatchParticipant.id == participant_id).values(
                rank=rank, reward=str(reward), kills=kills if isinstance(kills, int) else None
            )
        )

        if reward > 0:
            win_result = await db.execute(
                text("""UPDATE users SET
                    balance = balance + :reward,
                    tournament_wins = tournament_wins + 1,
                    daily_tournament_wins = CASE WHEN daily_task_date = :today THEN daily_tournament_wins + 1 ELSE 1 END,
                    daily_task_date = :today
                WHERE id = (SELECT user_id FROM match_participants WHERE id = :pid)
                RETURNING id, daily_tournament_wins"""),
                {"reward": reward, "today": today, "pid": participant_id},
            )
            win_row = win_result.fetchone()
            winner_id = win_row[0] if win_row else None
            daily_wins = win_row[1] if win_row else 0
            db.add(MatchEscrowTransaction(match_id=match_id, user_id=winner_id, type="prize_payout", amount=str(reward)))
            if daily_wins == 5:
                await db.execute(text("UPDATE users SET silver_coins = silver_coins + 10 WHERE id = :uid"), {"uid": winner_id})

    all_parts_result = await db.execute(
        select(MatchParticipant.user_id).where(MatchParticipant.match_id == match_id)
    )
    for row in all_parts_result.fetchall():
        await add_trust_score_event(db, row[0], "match_completed", 50, "Completed match without dispute", match_id)

    total_players = match.filled_slots or len(results)
    for r in results:
        part_result = await db.execute(
            select(MatchParticipant.user_id).where(MatchParticipant.id == r["participantId"])
        )
        part_row = part_result.fetchone()
        if not part_row:
            continue
        part_uid = part_row[0]
        rank = r.get("rank")
        if rank is None:
            continue
        delta = calc_elo_change(rank, total_players)
        await db.execute(
            text("""UPDATE users
                SET elo = GREATEST(0, elo + :delta),
                    elo_tier = CASE
                      WHEN GREATEST(0, elo + :delta) >= 2600 THEN 'Pro'
                      WHEN GREATEST(0, elo + :delta) >= 2200 THEN 'Diamond'
                      WHEN GREATEST(0, elo + :delta) >= 1800 THEN 'Platinum'
                      WHEN GREATEST(0, elo + :delta) >= 1400 THEN 'Gold'
                      WHEN GREATEST(0, elo + :delta) >= 1000 THEN 'Silver'
                      ELSE 'Bronze'
                    END
                WHERE id = :uid"""),
            {"delta": delta, "uid": part_uid},
        )

    if host_cut > 0:
        await db.execute(text("UPDATE users SET balance = balance + :cut WHERE id = :uid"), {"cut": host_cut, "uid": match.host_id})
        db.add(HostEarning(host_id=match.host_id, match_id=match_id, match_code=match.code, amount=str(host_cut)))
        db.add(MatchEscrowTransaction(match_id=match_id, user_id=match.host_id, type="host_commission", amount=str(host_cut)))

    if platform_cut > 0:
        db.add(PlatformEarning(host_id=match.host_id, match_id=match_id, match_code=match.code, amount=str(platform_cut)))
        db.add(MatchEscrowTransaction(match_id=match_id, user_id=None, type="platform_fee", amount=str(platform_cut)))

    if host_stake > 0:
        await db.execute(text("UPDATE users SET balance = balance + :amt WHERE id = :uid"), {"amt": host_stake, "uid": match.host_id})
        db.add(MatchEscrowTransaction(match_id=match_id, user_id=match.host_id, type="host_stake", amount=str(host_stake)))

    now = datetime.now(timezone.utc)
    await db.execute(
        text("""UPDATE matches SET
            status = 'completed',
            result_screenshot_urls = :screenshots,
            screenshot_uploaded_at = :uploaded_at,
            escrow_balance = '0',
            escrow_status = 'distributed',
            prize_distributed_at = :now
            WHERE id = :mid"""),
        {
            "screenshots": json.dumps(screenshot_urls or []),
            "uploaded_at": now if screenshot_urls else None,
            "now": now,
            "mid": match_id,
        },
    )
    await db.commit()

    parts_result = await db.execute(
        select(MatchParticipant.user_id, MatchParticipant.reward).where(MatchParticipant.match_id == match_id)
    )
    for row in parts_result.fetchall():
        uid, reward_str = row
        reward_val = float(reward_str) if reward_str else 0
        msg = (
            f"Match {match.code} results are in! You won {reward_val} GC 🏆"
            if reward_val > 0
            else f"Match {match.code} results are in. Better luck next time! 💪"
        )
        try:
            await notify(db, uid, "match_result", msg, f"/matches/{match_id}")
        except Exception:
            pass

    return {"success": True, "message": "Result submitted and rewards distributed!"}


@router.get("/matches/{match_id}/players")
async def get_match_players(
    match_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    match_result = await db.execute(select(Match).where(Match.id == match_id))
    match = match_result.scalar_one_or_none()
    can_see_full_uid = match and (user.role == "admin" or user.id == match.host_id)

    parts_result = await db.execute(
        select(MatchParticipant).where(MatchParticipant.match_id == match_id).order_by(MatchParticipant.team_number)
    )
    participants = parts_result.scalars().all()

    result_list = []
    for p in participants:
        players_result = await db.execute(
            select(MatchPlayer).where(MatchPlayer.participant_id == p.id).order_by(MatchPlayer.position)
        )
        players = players_result.scalars().all()

        user_result = await db.execute(
            select(User.trust_score, User.trust_tier, User.name, User.avatar, User.handle)
            .where(User.id == p.user_id)
        )
        user_row = user_result.fetchone()

        result_list.append({
            "id": p.id, "userId": p.user_id, "teamName": p.team_name,
            "teamNumber": p.team_number, "rank": p.rank, "reward": float(p.reward) if p.reward else None,
            "trustScore": user_row[0] if user_row else 500,
            "trustTier": user_row[1] if user_row else "bronze",
            "userName": user_row[2] if user_row else None,
            "userAvatar": user_row[3] if user_row else None,
            "userHandle": user_row[4] if (user_row and can_see_full_uid) else None,
            "kills": p.kills,
            "players": [
                {
                    "ign": pl.ign,
                    "uid": pl.uid if can_see_full_uid else (
                        ("•" * max(0, len(pl.uid) - 4) + pl.uid[-4:]) if pl.uid else "—"
                    ),
                    "position": pl.position,
                }
                for pl in players
            ],
        })

    return result_list


@router.put("/matches/{match_id}/leaderboard")
async def update_leaderboard(
    match_id: int,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    entries = body.get("entries", [])
    if not isinstance(entries, list) or not entries:
        raise HTTPException(400, detail={"error": "entries array is required"})

    match_result = await db.execute(select(Match).where(Match.id == match_id))
    match = match_result.scalar_one_or_none()
    if not match:
        raise HTTPException(404, detail={"error": "Match not found"})
    if user.id != match.host_id and user.role != "admin":
        raise HTTPException(403, detail={"error": "Only the host can update the leaderboard"})

    for entry in entries:
        await db.execute(
            update(MatchParticipant).where(
                and_(MatchParticipant.id == entry["participantId"], MatchParticipant.match_id == match_id)
            ).values(kills=entry.get("kills"), rank=entry.get("rank"))
        )

    await db.commit()

    try:
        from app.websocket.manager import sio
        await sio.emit("match:leaderboard", {"matchId": match_id})
    except Exception:
        pass

    return {"success": True}


@router.delete("/matches/{match_id}/participants/{participant_id}")
async def kick_participant(
    match_id: int,
    participant_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    match_result = await db.execute(select(Match).where(Match.id == match_id))
    match = match_result.scalar_one_or_none()
    if not match:
        raise HTTPException(404, detail={"error": "Match not found"})
    if user.id != match.host_id and user.role != "admin":
        raise HTTPException(403, detail={"error": "Only the host can remove players"})
    if match.status == "completed":
        raise HTTPException(400, detail={"error": "Cannot kick players from a completed match"})

    part_result = await db.execute(
        select(MatchParticipant).where(
            and_(MatchParticipant.id == participant_id, MatchParticipant.match_id == match_id)
        )
    )
    participant = part_result.scalar_one_or_none()
    if not participant:
        raise HTTPException(404, detail={"error": "Participant not found"})

    entry_fee = float(match.entry_fee or 0)
    refund_amount = entry_fee * (match.team_size or 1)

    if refund_amount > 0:
        await db.execute(
            text("UPDATE users SET balance = balance + :amt WHERE id = :uid"),
            {"amt": refund_amount, "uid": participant.user_id},
        )
        db.add(MatchEscrowTransaction(match_id=match_id, user_id=participant.user_id, type="refund", amount=str(refund_amount)))

    await db.execute(delete(MatchPlayer).where(MatchPlayer.participant_id == participant_id))
    await db.delete(participant)
    await db.execute(
        text("UPDATE matches SET filled_slots = GREATEST(0, filled_slots - :ts), escrow_balance = GREATEST(0, escrow_balance - :amt) WHERE id = :mid"),
        {"ts": match.team_size or 1, "amt": refund_amount, "mid": match_id},
    )
    await db.commit()

    try:
        from app.websocket.manager import sio
        await sio.emit("match:updated", {"id": match_id})
    except Exception:
        pass

    return {"success": True, "message": "Player kicked and entry fee refunded"}


@router.get("/players/{user_id}/matches")
async def get_player_matches(
    user_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    parts_result = await db.execute(
        select(MatchParticipant).where(MatchParticipant.user_id == user_id)
    )
    participations = parts_result.scalars().all()

    result_list = []
    for p in participations:
        match_result = await db.execute(select(Match).where(Match.id == p.match_id))
        match = match_result.scalar_one_or_none()
        if match:
            result_list.append(await serialize_match(match, current_user.id, db))

    return result_list


@router.get("/my-matches")
async def my_matches(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if user.role in ("host", "admin"):
        result = await db.execute(select(Match).where(Match.host_id == user.id))
        all_matches = result.scalars().all()
        serialized = [await serialize_match(m, user.id, db) for m in all_matches]
        participated = [m for m in serialized if m["status"] != "completed"]
        history = [m for m in serialized if m["status"] == "completed"]
        return {"participated": participated, "history": history}

    parts_result = await db.execute(
        select(MatchParticipant).where(MatchParticipant.user_id == user.id)
    )
    participations = parts_result.scalars().all()

    valid_matches = []
    for p in participations:
        match_result = await db.execute(select(Match).where(Match.id == p.match_id))
        match = match_result.scalar_one_or_none()
        if match:
            valid_matches.append(await serialize_match(match, user.id, db))

    participated = [m for m in valid_matches if m["status"] != "completed"]
    history = [m for m in valid_matches if m["status"] == "completed"]
    return {"participated": participated, "history": history}


@router.post("/matches/{match_id}/review")
async def review_match(
    match_id: int,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if user.role != "player":
        raise HTTPException(403, detail={"error": "Only players can review hosts"})

    match_result = await db.execute(select(Match).where(Match.id == match_id))
    match = match_result.scalar_one_or_none()
    if not match:
        raise HTTPException(404, detail={"error": "Match not found"})
    if match.status != "completed":
        raise HTTPException(400, detail={"error": "Can only review completed matches"})

    part_result = await db.execute(
        select(MatchParticipant).where(
            and_(MatchParticipant.match_id == match_id, MatchParticipant.user_id == user.id)
        )
    )
    if not part_result.scalar_one_or_none():
        raise HTTPException(403, detail={"error": "You did not participate in this match"})

    existing = await db.execute(
        select(HostRating).where(and_(HostRating.match_id == match_id, HostRating.rater_id == user.id))
    )
    if existing.scalar_one_or_none():
        raise HTTPException(400, detail={"error": "You have already reviewed this match"})

    overall_rating = int(body.get("overallRating") or body.get("rating") or 0)
    if overall_rating < 1 or overall_rating > 5:
        raise HTTPException(400, detail={"error": "Rating must be between 1 and 5"})

    db.add(HostRating(
        match_id=match_id, rater_id=user.id, host_id=match.host_id,
        prize_on_time=body.get("prizeOnTime", True),
        room_code_on_time=body.get("roomCodeOnTime", True),
        overall_rating=overall_rating,
    ))
    db.add(HostReview(
        match_id=match_id, reviewer_id=user.id, host_id=match.host_id,
        rating=overall_rating,
        comment=str(body["comment"]).strip() if body.get("comment") else None,
    ))
    await recompute_host_rating(db, match.host_id)
    await db.commit()
    return {"success": True}


@router.get("/matches/{match_id}/bracket")
async def get_bracket(
    match_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(TournamentBracket).where(TournamentBracket.match_id == match_id))
    bracket = result.scalar_one_or_none()
    if not bracket:
        raise HTTPException(404, detail={"error": "No bracket found"})
    return {"matchId": bracket.match_id, "bracketData": json.loads(bracket.bracket_data)}


@router.post("/matches/{match_id}/bracket")
async def create_bracket(
    match_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    match_result = await db.execute(select(Match).where(Match.id == match_id))
    match = match_result.scalar_one_or_none()
    if not match:
        raise HTTPException(404, detail={"error": "Match not found"})
    if match.host_id != user.id and user.role != "admin":
        raise HTTPException(403, detail={"error": "Not authorized"})
    if not match.is_esports_only:
        raise HTTPException(400, detail={"error": "Brackets are only for esports matches"})

    existing = await db.execute(select(TournamentBracket).where(TournamentBracket.match_id == match_id))
    if existing.scalar_one_or_none():
        raise HTTPException(400, detail={"error": "Bracket already exists"})

    teams_result = await db.execute(
        select(MatchParticipant).where(MatchParticipant.match_id == match_id).order_by(MatchParticipant.team_number)
    )
    teams = teams_result.scalars().all()
    if len(teams) < 2:
        raise HTTPException(400, detail={"error": "Need at least 2 teams to create a bracket"})

    team_names = [t.team_name or f"Team {t.team_number}" for t in teams]
    n = len(team_names)
    round_names = ["Round of 16", "Quarter-Final", "Semi-Final", "Final"]

    slots = 1
    while slots < n:
        slots *= 2
    total_rounds = slots.bit_length() - 1

    rounds = []
    for r in range(total_rounds):
        match_count = slots // (2 ** (r + 1))
        idx = len(round_names) - (total_rounds - r)
        name = round_names[idx] if 0 <= idx < len(round_names) else f"Round {r + 1}"
        m_list = []
        for i in range(match_count):
            t1 = team_names[i * 2] if r == 0 and i * 2 < len(team_names) else None
            t2 = team_names[i * 2 + 1] if r == 0 and i * 2 + 1 < len(team_names) else None
            winner = t1 if (t1 and not t2) else None
            m_list.append({"id": f"r{r+1}m{i+1}", "team1": t1, "team2": t2, "winner": winner})
        rounds.append({"name": name, "roundNumber": r + 1, "matches": m_list})

    bracket_data = {"rounds": rounds}
    db.add(TournamentBracket(match_id=match_id, bracket_data=json.dumps(bracket_data)))
    await db.commit()
    return {"matchId": match_id, "bracketData": bracket_data}


@router.put("/matches/{match_id}/bracket")
async def update_bracket(
    match_id: int,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    match_result = await db.execute(select(Match).where(Match.id == match_id))
    match = match_result.scalar_one_or_none()
    if not match:
        raise HTTPException(404, detail={"error": "Match not found"})
    if match.host_id != user.id and user.role != "admin":
        raise HTTPException(403, detail={"error": "Not authorized"})

    bracket_data = body.get("bracketData")
    if not bracket_data:
        raise HTTPException(400, detail={"error": "bracketData required"})

    await db.execute(
        text("UPDATE tournament_brackets SET bracket_data = :bd, updated_at = NOW() WHERE match_id = :mid"),
        {"bd": json.dumps(bracket_data), "mid": match_id},
    )
    await db.commit()
    return {"matchId": match_id, "bracketData": bracket_data}
