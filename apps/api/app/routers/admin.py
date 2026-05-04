from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, delete, text, func
from typing import Optional
from datetime import datetime, timedelta, timezone
from app.database import get_db
from app.models.user import User, TrustScoreEvent, HostApplication, Complaint
from app.models.match import Match, MatchParticipant, MatchPlayer, MatchEscrowTransaction
from app.models.wallet import AddBalanceRequest, WithdrawalRequest, HostEarning, PlatformEarning
from app.models.auction import Auction, AuctionTeam, AuctionPlayer, AuctionBid, AuctionResult
from app.models.social import Notification
from app.core.auth import get_current_user, require_admin
from app.core.security import hash_password
from app.services.notify_service import notify
from app.services.elo_service import get_trust_tier

router = APIRouter()


@router.get("/admin/dashboard")
async def admin_dashboard(
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    players_result = await db.execute(select(User).where(User.role == "player"))
    all_players = players_result.scalars().all()

    hosts_result = await db.execute(select(User).where(User.role == "host"))
    hosts = hosts_result.scalars().all()

    admins_result = await db.execute(select(User).where(User.role == "admin"))
    admins = admins_result.scalars().all()

    matches_result = await db.execute(select(Match))
    all_matches = matches_result.scalars().all()

    withdrawals_result = await db.execute(
        select(WithdrawalRequest).where(WithdrawalRequest.status == "pending")
    )
    pending_withdrawals = withdrawals_result.scalars().all()

    complaints_result = await db.execute(select(Complaint))
    complaints = complaints_result.scalars().all()

    active_players = [p for p in all_players if p.status == "active"]
    pending_kyc = [p for p in all_players if p.status == "pending"]
    live_matches = [m for m in all_matches if m.status == "live"]
    flagged_players = [p for p in all_players if (p.trust_score or 500) < 300 or p.status == "banned"]
    flagged_hosts = [h for h in hosts if h.host_badge == "Flagged Host"]

    completed_matches = [m for m in all_matches if m.status == "completed"]
    total_revenue = sum(m.filled_slots * float(m.entry_fee or 0) for m in completed_matches)
    platform_fees = total_revenue * 0.05

    return {
        "totalPlayers": len(all_players),
        "activePlayers": len(active_players),
        "pendingKyc": len(pending_kyc),
        "hosts": len(hosts),
        "totalMatches": len(all_matches),
        "liveNow": len(live_matches),
        "pendingWithdrawals": len(pending_withdrawals),
        "totalRevenue": total_revenue,
        "platformFees": platform_fees,
        "complaintsCount": len(complaints),
        "adminList": [{"id": a.id, "email": a.email, "name": a.name, "role": a.role} for a in admins],
        "flaggedPlayers": [
            {"id": p.id, "email": p.email, "name": p.name, "handle": p.handle,
             "trustScore": p.trust_score, "trustTier": p.trust_tier, "status": p.status}
            for p in flagged_players
        ],
        "flaggedHosts": [
            {"id": h.id, "email": h.email, "name": h.name, "handle": h.handle,
             "hostRatingAvg": float(h.host_rating_avg or 0), "hostRatingCount": h.host_rating_count,
             "hostBadge": h.host_badge}
            for h in flagged_hosts
        ],
        "hostList": [
            {"id": h.id, "email": h.email, "name": h.name, "role": h.role, "game": h.game,
             "recommended": h.recommended, "hostRatingAvg": float(h.host_rating_avg or 0),
             "hostRatingCount": h.host_rating_count, "hostBadge": h.host_badge}
            for h in hosts
        ],
    }


@router.get("/admin/players")
async def list_players(
    search: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.role == "player"))
    players = result.scalars().all()

    if search:
        s = search.lower()
        players = [
            p for p in players
            if (p.name and s in p.name.lower())
            or s in p.email.lower()
            or (p.game_uid and s in p.game_uid)
        ]
    if status and status != "all":
        players = [p for p in players if p.status == status]

    result_list = []
    for p in players:
        parts_result = await db.execute(select(MatchParticipant).where(MatchParticipant.user_id == p.id))
        parts = parts_result.scalars().all()
        result_list.append({
            "id": p.id, "name": p.name, "email": p.email, "uid": p.game_uid, "handle": p.handle,
            "balance": float(p.balance or 0), "status": p.status,
            "matchesPlayed": len(parts), "earlyBird": p.early_bird or False,
        })
    return result_list


@router.post("/admin/players/{player_id}/verify")
async def verify_player(
    player_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(
        text("UPDATE users SET status = 'active' WHERE id = :id"), {"id": player_id}
    )
    await db.commit()
    return {"success": True}


@router.post("/admin/players/{player_id}/ban")
async def ban_player(
    player_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.id == player_id))
    player = result.scalar_one_or_none()
    if not player:
        raise HTTPException(404, detail={"error": "Player not found"})

    next_score = max(0, min(1000, (player.trust_score or 500) - 200))
    player.status = "banned"
    player.trust_score = next_score
    player.trust_tier = get_trust_tier(next_score)

    db.add(TrustScoreEvent(
        user_id=player_id, event_type="admin_ban", point_change=-200, reason="Banned by admin"
    ))
    await db.commit()
    return {"success": True}


@router.delete("/admin/players/{player_id}")
async def delete_player(
    player_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.id == player_id))
    player = result.scalar_one_or_none()
    if not player:
        raise HTTPException(404, detail={"error": "Player not found"})
    if player.role != "player":
        raise HTTPException(400, detail={"error": "Only player accounts can be deleted"})
    await db.delete(player)
    await db.commit()
    return {"success": True}


@router.post("/admin/players/{player_id}/add-balance")
async def admin_add_balance(
    player_id: int,
    body: dict,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    amount = float(str(body.get("amount", 0)))
    if amount <= 0:
        raise HTTPException(400, detail={"error": "Invalid amount"})
    await db.execute(
        text("UPDATE users SET balance = balance + :amount WHERE id = :id"),
        {"amount": amount, "id": player_id},
    )
    await db.commit()
    return {"success": True}


@router.post("/admin/players/{player_id}/set-balance")
async def admin_set_balance(
    player_id: int,
    body: dict,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    amount = float(str(body.get("amount", 0)))
    if amount < 0:
        raise HTTPException(400, detail={"error": "Invalid amount"})
    await db.execute(
        text("UPDATE users SET balance = :amount WHERE id = :id"),
        {"amount": amount, "id": player_id},
    )
    await db.commit()
    return {"success": True}


@router.get("/admin/finance/add-requests")
async def list_add_requests(
    status: Optional[str] = Query(None),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(AddBalanceRequest))
    requests = result.scalars().all()
    if status and status != "all":
        requests = [r for r in requests if r.status == status]

    output = []
    for r in requests:
        user_result = await db.execute(select(User).where(User.id == r.user_id))
        u = user_result.scalar_one_or_none()
        output.append({
            "id": r.id, "userId": r.user_id,
            "userName": u.name or u.email if u else None,
            "userEmail": u.email if u else None,
            "amount": float(r.amount), "status": r.status,
            "utrNumber": r.utr_number, "receiptUrl": r.receipt_url,
            "createdAt": r.created_at.isoformat() if r.created_at else None,
        })
    return output


@router.post("/admin/finance/add-requests/{req_id}/approve")
async def approve_add_request(
    req_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(AddBalanceRequest).where(AddBalanceRequest.id == req_id))
    req = result.scalar_one_or_none()
    if not req:
        raise HTTPException(404, detail={"error": "Request not found"})
    if req.status != "pending":
        raise HTTPException(400, detail={"error": "Request has already been processed"})

    amount = float(req.amount)
    req.status = "approved"
    await db.execute(
        text("UPDATE users SET balance = balance + :amount WHERE id = :uid"),
        {"amount": amount, "uid": req.user_id},
    )
    await db.commit()

    try:
        await notify(db, req.user_id, "balance_approved", f"Your deposit of ₹{amount} has been approved! 💰", "/wallet")
    except Exception:
        pass

    return {"success": True}


@router.post("/admin/finance/add-requests/{req_id}/reject")
async def reject_add_request(
    req_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(AddBalanceRequest).where(AddBalanceRequest.id == req_id))
    req = result.scalar_one_or_none()
    if not req:
        raise HTTPException(404, detail={"error": "Not found"})
    req.status = "rejected"
    await db.commit()

    try:
        await notify(db, req.user_id, "balance_rejected",
                     f"Your deposit request of ₹{float(req.amount)} was rejected. Contact support for help.", "/wallet")
    except Exception:
        pass

    return {"success": True}


@router.get("/admin/finance/withdrawals")
async def list_withdrawals(
    status: Optional[str] = Query(None),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(WithdrawalRequest))
    requests = result.scalars().all()
    if status and status != "all":
        requests = [r for r in requests if r.status == status]

    output = []
    for r in requests:
        user_result = await db.execute(select(User).where(User.id == r.user_id))
        u = user_result.scalar_one_or_none()
        output.append({
            "id": r.id, "userId": r.user_id,
            "userName": u.name or u.email if u else None,
            "userEmail": u.email if u else None,
            "amount": float(r.amount), "status": r.status,
            "upiId": r.upi_id,
            "createdAt": r.created_at.isoformat() if r.created_at else None,
        })
    return output


@router.post("/admin/finance/withdrawals/{req_id}/approve")
async def approve_withdrawal(
    req_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(WithdrawalRequest).where(WithdrawalRequest.id == req_id))
    req = result.scalar_one_or_none()
    if not req:
        raise HTTPException(404, detail={"error": "Not found"})
    if req.status != "pending":
        raise HTTPException(400, detail={"error": "Request has already been processed"})
    req.status = "approved"
    await db.commit()

    try:
        await notify(db, req.user_id, "withdrawal_approved",
                     f"Your withdrawal of ₹{float(req.amount)} has been approved and sent to your UPI! 🎉", "/wallet")
    except Exception:
        pass

    return {"success": True}


@router.post("/admin/finance/withdrawals/{req_id}/reject")
async def reject_withdrawal(
    req_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(WithdrawalRequest).where(WithdrawalRequest.id == req_id))
    req = result.scalar_one_or_none()
    if not req:
        raise HTTPException(404, detail={"error": "Not found"})
    if req.status != "pending":
        raise HTTPException(400, detail={"error": "Request has already been processed"})

    amount = float(req.amount)
    req.status = "rejected"
    await db.execute(
        text("UPDATE users SET balance = balance + :amount WHERE id = :uid"),
        {"amount": amount, "uid": req.user_id},
    )
    await db.commit()

    try:
        await notify(db, req.user_id, "withdrawal_rejected",
                     f"Your withdrawal of ₹{amount} was rejected. The amount has been returned to your wallet.", "/wallet")
    except Exception:
        pass

    return {"success": True}


@router.post("/admin/create-host")
async def create_host(
    body: dict,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    email = body.get("email")
    password = body.get("password")
    name = body.get("name")
    game = body.get("game")

    if not email or not password:
        raise HTTPException(400, detail={"error": "Email and password required"})

    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none():
        raise HTTPException(400, detail={"error": "Email already exists"})

    base_handle = "".join(c for c in (name or "host").lower().replace(" ", "_") if c.isalnum() or c == "_")
    handle = base_handle
    suffix = 1
    while True:
        taken = await db.execute(select(User).where(User.handle == handle))
        if not taken.scalar_one_or_none():
            break
        handle = f"{base_handle}_{suffix}"
        suffix += 1

    user = User(
        email=email, password=hash_password(password), name=name,
        handle=handle, game=game, role="host", status="active", profile_setup=True, balance=0,
    )
    db.add(user)
    await db.commit()
    return {"success": True}


@router.post("/admin/create-admin")
async def create_admin_user(
    body: dict,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    email = body.get("email")
    password = body.get("password")
    name = body.get("name")

    if not email or not password:
        raise HTTPException(400, detail={"error": "Email and password required"})

    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none():
        raise HTTPException(400, detail={"error": "Email already exists"})

    user = User(
        email=email, password=hash_password(password), name=name,
        role="admin", status="active", profile_setup=True, balance=0,
    )
    db.add(user)
    await db.commit()
    return {"success": True}


@router.delete("/admin/hosts/{host_id}")
async def delete_host(
    host_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(User).where(and_(User.id == host_id, User.role == "host"))
    )
    host = result.scalar_one_or_none()
    if not host:
        raise HTTPException(404, detail={"error": "Host not found"})

    matches_result = await db.execute(select(Match.id).where(Match.host_id == host_id))
    match_ids = [row[0] for row in matches_result.fetchall()]

    if match_ids:
        parts_result = await db.execute(
            select(MatchParticipant.id).where(MatchParticipant.match_id.in_(match_ids))
        )
        part_ids = [row[0] for row in parts_result.fetchall()]
        if part_ids:
            await db.execute(delete(MatchPlayer).where(MatchPlayer.participant_id.in_(part_ids)))
        await db.execute(delete(MatchParticipant).where(MatchParticipant.match_id.in_(match_ids)))
        await db.execute(delete(HostEarning).where(HostEarning.match_id.in_(match_ids)))
        await db.execute(delete(PlatformEarning).where(PlatformEarning.match_id.in_(match_ids)))
        await db.execute(delete(Match).where(Match.id.in_(match_ids)))

    auctions_result = await db.execute(select(Auction.id).where(Auction.host_id == host_id))
    auction_ids = [row[0] for row in auctions_result.fetchall()]

    if auction_ids:
        teams_result = await db.execute(select(AuctionTeam.id).where(AuctionTeam.auction_id.in_(auction_ids)))
        team_ids = [row[0] for row in teams_result.fetchall()]
        if team_ids:
            await db.execute(delete(AuctionPlayer).where(AuctionPlayer.team_id.in_(team_ids)))
        await db.execute(delete(AuctionResult).where(AuctionResult.auction_id.in_(auction_ids)))
        await db.execute(delete(AuctionBid).where(AuctionBid.auction_id.in_(auction_ids)))
        await db.execute(delete(AuctionTeam).where(AuctionTeam.auction_id.in_(auction_ids)))
        await db.execute(delete(Auction).where(Auction.id.in_(auction_ids)))

    await db.delete(host)
    await db.commit()
    return {"success": True}


@router.patch("/admin/hosts/{host_id}/recommend")
async def toggle_recommend_host(
    host_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(User).where(and_(User.id == host_id, User.role == "host"))
    )
    host = result.scalar_one_or_none()
    if not host:
        raise HTTPException(404, detail={"error": "Host not found"})
    host.recommended = not host.recommended
    await db.commit()
    return {"recommended": host.recommended}


@router.get("/admin/complaints")
async def list_complaints(
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Complaint).order_by(Complaint.created_at))
    complaints = result.scalars().all()

    output = []
    for c in complaints:
        user_result = await db.execute(select(User).where(User.id == c.user_id))
        u = user_result.scalar_one_or_none()
        parts_result = await db.execute(
            select(func.count()).where(MatchParticipant.user_id == c.user_id)
        )
        match_count = parts_result.scalar() or 0
        output.append({
            "id": c.id, "userId": c.user_id,
            "userName": u.name or u.email if u else None,
            "userHandle": u.handle if u else None, "userAvatar": u.avatar if u else None,
            "userWallet": float(u.balance) if u else None, "userEmail": u.email if u else None,
            "userRole": u.role if u else "player", "userMatchCount": match_count,
            "subject": c.subject, "description": c.description,
            "hostHandle": c.host_handle, "imageUrl": c.image_url,
            "createdAt": c.created_at.isoformat() if c.created_at else None,
        })
    return output


@router.get("/admin/platform-earnings")
async def get_platform_earnings(
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(PlatformEarning).order_by(PlatformEarning.created_at))
    earnings = result.scalars().all()

    output = []
    for e in earnings:
        host_result = await db.execute(select(User).where(User.id == e.host_id))
        host = host_result.scalar_one_or_none()
        output.append({
            "id": e.id, "matchCode": e.match_code,
            "amount": str(e.amount),
            "createdAt": e.created_at.isoformat() if e.created_at else None,
            "hostName": host.name or host.email if host else "Unknown Host",
            "hostHandle": host.handle if host else None,
        })

    total = sum(float(e.amount) for e in earnings)
    return {"earnings": output, "total": f"{total:.2f}"}


@router.delete("/admin/platform-earnings")
async def clear_platform_earnings(admin: User = Depends(require_admin), db: AsyncSession = Depends(get_db)):
    await db.execute(delete(PlatformEarning))
    await db.commit()
    return {"success": True}


@router.get("/admin/earnings")
async def get_admin_earnings(
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    thirty_days_ago = now - timedelta(days=30)
    seven_days_ago = now - timedelta(days=7)
    start_of_month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    result = await db.execute(
        select(PlatformEarning).order_by(PlatformEarning.created_at.desc())
    )
    all_earnings = result.scalars().all()

    total_all_time = sum(float(e.amount) for e in all_earnings)
    last_30 = [e for e in all_earnings if e.created_at and e.created_at.replace(tzinfo=timezone.utc) >= thirty_days_ago]
    last_7 = [e for e in all_earnings if e.created_at and e.created_at.replace(tzinfo=timezone.utc) >= seven_days_ago]
    this_month = [e for e in all_earnings if e.created_at and e.created_at.replace(tzinfo=timezone.utc) >= start_of_month]

    daily_map: dict[str, float] = {}
    for i in range(29, -1, -1):
        day = (now - timedelta(days=i)).strftime("%Y-%m-%d")
        daily_map[day] = 0
    for e in last_30:
        if e.created_at:
            day = e.created_at.strftime("%Y-%m-%d")
            if day in daily_map:
                daily_map[day] = daily_map[day] + float(e.amount)

    daily_breakdown = [{"date": k, "amount": v} for k, v in daily_map.items()]

    game_map: dict[str, float] = {}
    for e in all_earnings:
        match_result = await db.execute(select(Match.game).where(Match.id == e.match_id))
        row = match_result.fetchone()
        game = row[0] if row else "Unknown"
        game_map[game] = game_map.get(game, 0) + float(e.amount)

    by_game = sorted([{"game": g, "amount": a} for g, a in game_map.items()], key=lambda x: x["amount"], reverse=True)

    recent = [
        {"id": e.id, "matchId": e.match_id, "matchCode": e.match_code,
         "amount": float(e.amount), "createdAt": e.created_at.isoformat() if e.created_at else None}
        for e in all_earnings[:30]
    ]

    return {
        "totalAllTime": total_all_time,
        "totalLast30": sum(float(e.amount) for e in last_30),
        "totalLast7": sum(float(e.amount) for e in last_7),
        "totalThisMonth": sum(float(e.amount) for e in this_month),
        "dailyBreakdown": daily_breakdown,
        "byGame": by_game,
        "recentEarnings": recent,
    }


@router.get("/admin/matches")
async def list_all_matches(
    status: Optional[str] = Query(None),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Match).order_by(Match.created_at.desc()))
    matches = result.scalars().all()
    if status and status != "all":
        matches = [m for m in matches if m.status == status]

    output = []
    for m in matches:
        host_result = await db.execute(select(User.name, User.handle).where(User.id == m.host_id))
        host_row = host_result.fetchone()
        output.append({
            "id": m.id, "code": m.code, "game": m.game, "mode": m.mode,
            "status": m.status, "entryFee": float(m.entry_fee),
            "slots": m.slots, "filledSlots": m.filled_slots,
            "startTime": m.start_time.isoformat() if m.start_time else None,
            "hostName": host_row[0] if host_row else "Unknown",
            "hostHandle": host_row[1] if host_row else None,
            "createdAt": m.created_at.isoformat() if m.created_at else None,
        })
    return output


@router.delete("/admin/matches/{match_id}")
async def admin_delete_match(
    match_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Match).where(Match.id == match_id))
    match = result.scalar_one_or_none()
    if not match:
        raise HTTPException(404, detail={"error": "Match not found"})

    parts_result = await db.execute(select(MatchParticipant.id).where(MatchParticipant.match_id == match_id))
    part_ids = [row[0] for row in parts_result.fetchall()]

    if part_ids:
        await db.execute(delete(MatchPlayer).where(MatchPlayer.participant_id.in_(part_ids)))
    await db.execute(delete(MatchParticipant).where(MatchParticipant.match_id == match_id))
    await db.execute(delete(HostEarning).where(HostEarning.match_id == match_id))
    await db.execute(delete(PlatformEarning).where(PlatformEarning.match_id == match_id))
    await db.delete(match)
    await db.commit()
    return {"success": True}


@router.post("/admin/broadcast")
async def broadcast(
    body: dict,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    message = (body.get("message") or "").strip()
    if not message:
        raise HTTPException(400, detail={"error": "Message is required"})

    target = body.get("target")
    link = body.get("link", "/")

    if target == "players":
        result = await db.execute(select(User.id).where(User.role == "player"))
    elif target == "hosts":
        result = await db.execute(select(User.id).where(User.role == "host"))
    else:
        result = await db.execute(select(User.id).where(User.role != "admin"))

    user_ids = [row[0] for row in result.fetchall()]
    for uid in user_ids:
        try:
            await notify(db, uid, "admin_broadcast", message, link)
        except Exception:
            pass

    return {"success": True, "sent": len(user_ids)}


@router.get("/admin/hosts-list")
async def list_hosts(
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.role == "host"))
    hosts = result.scalars().all()

    output = []
    for h in hosts:
        matches_result = await db.execute(select(Match).where(Match.host_id == h.id))
        matches = matches_result.scalars().all()
        output.append({
            "id": h.id, "email": h.email, "name": h.name, "handle": h.handle,
            "game": h.game, "recommended": h.recommended,
            "hostRatingAvg": float(h.host_rating_avg or 0), "hostRatingCount": h.host_rating_count,
            "hostBadge": h.host_badge,
            "totalMatches": len(matches),
            "balance": float(h.balance or 0),
            "status": h.status,
        })
    return output


@router.get("/admin/host-applications")
async def list_host_applications(
    status: Optional[str] = Query(None),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    query = select(HostApplication)
    if status and status != "all":
        query = query.where(HostApplication.status == status)
    result = await db.execute(query)
    apps = result.scalars().all()

    output = []
    for a in apps:
        user_result = await db.execute(select(User).where(User.id == a.user_id))
        u = user_result.scalar_one_or_none()
        output.append({
            "id": a.id, "userId": a.user_id, "handle": a.handle,
            "name": a.name, "gameIgn": a.game_ign, "phoneNumber": a.phone_number,
            "experience": a.experience, "previousHosting": a.previous_hosting,
            "proofImages": a.proof_images, "status": a.status, "adminNotes": a.admin_notes,
            "createdAt": a.created_at.isoformat() if a.created_at else None,
            "userName": u.name if u else None, "userEmail": u.email if u else None,
        })
    return output


@router.post("/admin/host-applications/{app_id}/approve")
async def approve_host_application(
    app_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(HostApplication).where(HostApplication.id == app_id))
    app = result.scalar_one_or_none()
    if not app:
        raise HTTPException(404, detail={"error": "Application not found"})

    app.status = "approved"
    await db.execute(
        text("UPDATE users SET role = 'host', status = 'active', profile_setup = true WHERE id = :uid"),
        {"uid": app.user_id},
    )
    await db.commit()

    try:
        await notify(db, app.user_id, "host_approved",
                     "Your host application has been approved! You can now create matches. 🎉", "/")
    except Exception:
        pass

    return {"success": True}


@router.post("/admin/host-applications/{app_id}/reject")
async def reject_host_application(
    app_id: int,
    body: dict,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(HostApplication).where(HostApplication.id == app_id))
    app = result.scalar_one_or_none()
    if not app:
        raise HTTPException(404, detail={"error": "Application not found"})

    app.status = "rejected"
    app.admin_notes = body.get("adminNotes") or body.get("reason")
    await db.commit()

    try:
        await notify(db, app.user_id, "host_rejected",
                     "Your host application was not approved at this time. Please contact support for details.", "/")
    except Exception:
        pass

    return {"success": True}


@router.post("/admin/players/{player_id}/early-bird")
async def toggle_early_bird(
    player_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.id == player_id))
    player = result.scalar_one_or_none()
    if not player:
        raise HTTPException(404, detail={"error": "User not found"})
    player.early_bird = not (player.early_bird or False)
    await db.commit()
    return {"earlyBird": player.early_bird}


@router.get("/admin/trust-events/{user_id}")
async def get_trust_events(
    user_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(TrustScoreEvent).where(TrustScoreEvent.user_id == user_id)
        .order_by(TrustScoreEvent.created_at.desc())
    )
    events = result.scalars().all()
    return [
        {
            "id": e.id, "eventType": e.event_type, "pointChange": e.point_change,
            "reason": e.reason, "matchId": e.match_id,
            "createdAt": e.created_at.isoformat() if e.created_at else None,
        }
        for e in events
    ]
