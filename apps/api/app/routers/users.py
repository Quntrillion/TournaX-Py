from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_, func, update, delete
from typing import Optional
from app.database import get_db
from app.models.user import User, Follow, SquadMember, SquadRequest, Complaint, EsportsStats
from app.models.match import Match, MatchParticipant
from app.models.social import Message, MessageReaction, MessageRequest, Notification
from app.core.auth import get_current_user
from app.services.notify_service import notify

router = APIRouter()


def _serialize_user_basic(u: User) -> dict:
    return {
        "id": u.id, "name": u.name, "handle": u.handle,
        "avatar": u.avatar or "🔥", "role": u.role, "game": u.game,
        "gameUid": u.game_uid,
    }


@router.get("/users/explore")
async def explore_users(
    search: Optional[str] = Query(None),
    game: Optional[str] = Query(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    admins_result = await db.execute(select(User).where(User.role == "admin"))
    admins = admins_result.scalars().all()

    host_query = select(User).where(User.role == "host")
    player_query = select(User).where(User.role == "player")

    if game:
        host_query = host_query.where(User.game == game)
        player_query = player_query.where(User.game == game)
    if search:
        cond = or_(User.handle.ilike(f"%{search}%"), User.name.ilike(f"%{search}%"))
        host_query = host_query.where(cond)
        player_query = player_query.where(cond)

    hosts_result = await db.execute(host_query)
    hosts = hosts_result.scalars().all()
    players_result = await db.execute(player_query)
    players = players_result.scalars().all()

    follows_result = await db.execute(select(Follow).where(Follow.follower_id == user.id))
    followed_ids = {f.following_id for f in follows_result.scalars().all()}

    def serialize(u: User) -> dict:
        return {
            "id": u.id, "name": u.name, "handle": u.handle,
            "avatar": u.avatar or "🔥", "role": u.role, "game": u.game,
            "followersCount": u.followers_count or 0, "followingCount": u.following_count or 0,
            "rating": float(u.host_rating_avg or 0) if u.role in ("host", "admin") else None,
            "matchesCount": u.paid_matches_played or 0,
            "isFollowing": u.id in followed_ids,
            "upcomingMatches": [], "activeMatches": [],
        }

    admin_profiles = [serialize(a) for a in admins]
    host_profiles = [serialize(h) for h in hosts[:5]]
    recommended_hosts = admin_profiles + host_profiles

    most_active_players = sorted(players, key=lambda p: p.paid_matches_played or 0, reverse=True)[:10]
    player_profiles = [serialize(p) for p in most_active_players]

    return {"recommendedHosts": recommended_hosts, "mostActivePlayers": player_profiles}


@router.get("/users/search")
async def search_users(
    q: str = Query(""),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not q.strip():
        return []

    search_filter = or_(User.handle.ilike(f"%{q}%"), User.name.ilike(f"%{q}%"))
    if user.game:
        query = select(User).where(and_(search_filter, User.game == user.game))
    else:
        query = select(User).where(search_filter)

    result = await db.execute(query)
    users = result.scalars().all()

    return [
        _serialize_user_basic(u)
        for u in users if u.id != user.id
    ][:20]


@router.get("/users/lft")
async def get_lft_players(
    game: Optional[str] = Query(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conditions = [User.is_lft == True, User.role == "player"]
    if game:
        conditions.append(User.game == game)

    result = await db.execute(
        select(User).where(and_(*conditions)).limit(20)
    )
    players = result.scalars().all()

    return [
        {
            "id": u.id, "name": u.name, "handle": u.handle, "avatar": u.avatar or "🔥",
            "game": u.game, "ingameRole": u.ingame_role, "lftRole": u.lft_role,
            "trustScore": u.trust_score, "trustTier": u.trust_tier,
            "elo": u.elo, "eloTier": u.elo_tier,
            "isEsportsPlayer": u.is_esports_player, "tournamentWins": u.tournament_wins,
            "state": u.state, "city": u.city,
        }
        for u in players
    ]


@router.post("/users/me/lft")
async def update_lft_status(
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user.is_lft = bool(body.get("isLFT", False))
    if "lftRole" in body:
        user.lft_role = body["lftRole"] or None
    await db.commit()
    return {"isLFT": user.is_lft, "lftRole": user.lft_role}


@router.get("/users/id/{user_id}")
async def get_user_by_id(
    user_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.id == user_id))
    u = result.scalar_one_or_none()
    if not u:
        raise HTTPException(404, detail={"error": "User not found"})
    return {
        "id": u.id, "name": u.name or u.handle or u.email,
        "handle": u.handle or "", "avatar": u.avatar or "🔥", "role": u.role, "game": u.game,
    }


@router.get("/users/me/squad")
async def get_my_squad(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(SquadMember).where(SquadMember.user_id == user.id))
    squad = result.scalars().all()

    linked_ids = [s.linked_user_id for s in squad if s.linked_user_id]
    linked_map: dict[int, User] = {}
    if linked_ids:
        lu_result = await db.execute(select(User).where(User.id.in_(linked_ids)))
        for lu in lu_result.scalars().all():
            linked_map[lu.id] = lu

    return [
        {
            "id": s.id, "name": s.name, "uid": s.uid, "ign": s.ign,
            "game": s.game, "role": s.role, "isIgl": s.is_igl, "isBackup": s.is_backup,
            "linkedUserId": s.linked_user_id,
            "linkedAvatar": linked_map[s.linked_user_id].avatar if s.linked_user_id and s.linked_user_id in linked_map else None,
            "linkedHandle": linked_map[s.linked_user_id].handle if s.linked_user_id and s.linked_user_id in linked_map else None,
        }
        for s in squad
    ]


@router.post("/users/me/squad")
async def add_squad_member(
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    squad_game = body.get("game") or user.game or None
    is_backup = bool(body.get("isBackup", False))
    linked_user_id = body.get("linkedUserId")

    result = await db.execute(
        select(SquadMember).where(
            and_(SquadMember.user_id == user.id, SquadMember.game == squad_game)
        )
    )
    existing = result.scalars().all()
    main_count = sum(1 for m in existing if not m.is_backup)
    backup_count = sum(1 for m in existing if m.is_backup)

    if is_backup and backup_count >= 2:
        raise HTTPException(400, detail={"error": "Maximum 2 backup members allowed."})
    if not is_backup and main_count >= 4:
        raise HTTPException(400, detail={"error": "Maximum 4 main members allowed."})

    linked_user = None
    if linked_user_id:
        lu_result = await db.execute(select(User).where(User.id == int(linked_user_id)))
        linked_user = lu_result.scalar_one_or_none()
        if not linked_user:
            raise HTTPException(400, detail={"error": "Linked user not found."})

    member = SquadMember(
        user_id=user.id,
        name=body.get("name") or (linked_user.name if linked_user else "Player"),
        uid=body.get("uid") or (linked_user.game_uid if linked_user else "—"),
        ign=body.get("ign") or (linked_user.game_ign if linked_user else None),
        game=squad_game, role=body.get("role"),
        is_igl=bool(body.get("isIgl", False)), is_backup=is_backup,
        linked_user_id=linked_user_id,
    )
    db.add(member)
    await db.commit()
    await db.refresh(member)

    return {
        "id": member.id, "name": member.name, "uid": member.uid, "ign": member.ign,
        "game": member.game, "role": member.role, "isIgl": member.is_igl,
        "isBackup": member.is_backup, "linkedUserId": member.linked_user_id,
    }


@router.delete("/users/me/squad/{member_id}")
async def remove_squad_member(
    member_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(SquadMember).where(
            and_(SquadMember.id == member_id, SquadMember.user_id == user.id)
        )
    )
    member = result.scalar_one_or_none()
    if not member:
        raise HTTPException(404, detail={"error": "Squad member not found"})

    await db.delete(member)
    await db.commit()
    return {"success": True}


@router.get("/users/me/squad-requests")
async def get_squad_requests(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(SquadRequest).where(
            and_(SquadRequest.to_user_id == user.id, SquadRequest.status == "pending")
        )
    )
    requests = result.scalars().all()

    from_ids = [r.from_user_id for r in requests]
    from_map: dict[int, User] = {}
    if from_ids:
        from_result = await db.execute(select(User).where(User.id.in_(from_ids)))
        for u in from_result.scalars().all():
            from_map[u.id] = u

    return [
        {
            "id": r.id, "game": r.game, "role": r.role, "isBackup": r.is_backup,
            "status": r.status, "createdAt": r.created_at.isoformat() if r.created_at else None,
            "fromUserId": r.from_user_id,
            "fromName": from_map[r.from_user_id].name if r.from_user_id in from_map else None,
            "fromHandle": from_map[r.from_user_id].handle if r.from_user_id in from_map else None,
            "fromAvatar": from_map[r.from_user_id].avatar if r.from_user_id in from_map else None,
        }
        for r in requests
    ]


@router.post("/users/{handle}/squad-request")
async def send_squad_request(
    handle: str,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    game = body.get("game")
    if not game:
        raise HTTPException(400, detail={"error": "Game is required"})

    target_result = await db.execute(select(User).where(User.handle == handle))
    target = target_result.scalar_one_or_none()
    if not target:
        raise HTTPException(404, detail={"error": "User not found"})
    if target.id == user.id:
        raise HTTPException(400, detail={"error": "Cannot invite yourself"})

    existing_result = await db.execute(
        select(SquadRequest).where(
            and_(SquadRequest.from_user_id == user.id, SquadRequest.to_user_id == target.id, SquadRequest.status == "pending")
        )
    )
    if existing_result.scalar_one_or_none():
        raise HTTPException(400, detail={"error": "Already sent a pending invite to this player"})

    req = SquadRequest(
        from_user_id=user.id, to_user_id=target.id, game=game,
        role=body.get("role"), uid=body.get("uid"), ign=body.get("ign"),
        is_backup=bool(body.get("isBackup", False)), status="pending",
    )
    db.add(req)
    await db.commit()

    try:
        msg = f"🤝 {user.name or user.handle} ne aapko {game} squad mein invite kiya!"
        await notify(db, target.id, "squad_invite", msg, "/notifications")
    except Exception:
        pass

    return {"success": True}


@router.put("/users/me/squad-requests/{request_id}")
async def respond_squad_request(
    request_id: int,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    action = body.get("action")
    if action not in ("accept", "reject"):
        raise HTTPException(400, detail={"error": "Action must be accept or reject"})

    result = await db.execute(
        select(SquadRequest).where(
            and_(SquadRequest.id == request_id, SquadRequest.to_user_id == user.id)
        )
    )
    req = result.scalar_one_or_none()
    if not req:
        raise HTTPException(404, detail={"error": "Request not found"})

    req.status = "accepted" if action == "accept" else "rejected"

    if action == "accept":
        existing_result = await db.execute(
            select(SquadMember).where(
                and_(SquadMember.user_id == req.from_user_id, SquadMember.game == req.game)
            )
        )
        existing = existing_result.scalars().all()
        main_count = sum(1 for m in existing if not m.is_backup)
        backup_count = sum(1 for m in existing if m.is_backup)

        if (req.is_backup and backup_count < 2) or (not req.is_backup and main_count < 4):
            member = SquadMember(
                user_id=req.from_user_id,
                name=user.name or user.handle or "Player",
                uid=req.uid or user.game_uid or "—",
                ign=req.ign or user.game_ign,
                game=req.game, role=req.role,
                is_igl=False, is_backup=req.is_backup, linked_user_id=user.id,
            )
            db.add(member)

        notif = Notification(
            user_id=req.from_user_id, type="squad_accepted",
            message=f"{user.name or user.handle} accepted your squad invite for {req.game}!",
        )
        db.add(notif)

    await db.commit()
    return {"success": True}


@router.get("/users/{handle}/has-played-with")
async def has_played_with(
    handle: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    host_result = await db.execute(select(User).where(User.handle == handle))
    host = host_result.scalar_one_or_none()
    if not host:
        return {"hasPlayed": False}

    hosted_matches_result = await db.execute(select(Match.id).where(Match.host_id == host.id))
    hosted_match_ids = [row[0] for row in hosted_matches_result.fetchall()]
    if not hosted_match_ids:
        return {"hasPlayed": False}

    participated_result = await db.execute(
        select(MatchParticipant).where(
            and_(MatchParticipant.user_id == current_user.id, MatchParticipant.match_id.in_(hosted_match_ids))
        ).limit(1)
    )
    return {"hasPlayed": participated_result.scalar_one_or_none() is not None}


@router.get("/users/me/esports-stats")
async def get_esports_stats(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(EsportsStats).where(EsportsStats.user_id == user.id))
    stats = result.scalars().all()
    return [{"game": s.game, "stats": s.stats} for s in stats]


@router.put("/users/me/esports-stats")
async def update_esports_stats(
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    game = body.get("game")
    if not game:
        raise HTTPException(400, detail={"error": "Game is required"})
    stats = body.get("stats", {})

    result = await db.execute(
        select(EsportsStats).where(
            and_(EsportsStats.user_id == user.id, EsportsStats.game == game)
        )
    )
    existing = result.scalar_one_or_none()
    if existing:
        existing.stats = stats
    else:
        db.add(EsportsStats(user_id=user.id, game=game, stats=stats))
    await db.commit()
    return {"success": True}


@router.put("/users/me/profile")
async def update_profile(
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if body.get("name"):
        user.name = body["name"]
    if body.get("handle"):
        user.handle = body["handle"]
    if body.get("avatar"):
        user.avatar = body["avatar"]

    user.instagram = body.get("instagram")
    user.discord = body.get("discord")
    user.x = body.get("x")
    user.bio = body.get("bio")
    user.state = body.get("state")

    if "profileAnimation" in body:
        user.profile_animation = body["profileAnimation"] or None
    if "profileColor" in body:
        user.profile_color = body["profileColor"] or None

    if user.role in ("host", "admin"):
        user.youtube = body.get("youtube")
        user.twitch = body.get("twitch")

    if user.role == "player":
        if body.get("game"):
            user.game = body["game"]
        if "gameUid" in body:
            user.game_uid = body["gameUid"] or None
        if "isEsportsPlayer" in body:
            user.is_esports_player = bool(body["isEsportsPlayer"])
        user.ingame_role = body.get("ingameRole")

    await db.commit()
    await db.refresh(user)

    try:
        from app.websocket.manager import sio
        await sio.emit("user:updated", {}, room=f"user-{user.id}")
    except Exception:
        pass

    return {
        "id": user.id, "email": user.email, "name": user.name, "handle": user.handle,
        "avatar": user.avatar, "game": user.game, "gameUid": user.game_uid,
        "role": user.role, "balance": float(user.balance or 0), "status": user.status,
        "profileSetup": user.profile_setup,
        "followersCount": user.followers_count or 0, "followingCount": user.following_count or 0,
        "instagram": user.instagram, "discord": user.discord, "x": user.x,
        "youtube": user.youtube, "twitch": user.twitch,
        "isEsportsPlayer": user.is_esports_player or False, "bio": user.bio,
        "ingameRole": user.ingame_role, "state": user.state,
        "profileAnimation": user.profile_animation, "profileColor": user.profile_color,
    }


@router.get("/notifications")
async def get_notifications(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.models.social import Notification
    result = await db.execute(
        select(Notification).where(Notification.user_id == user.id).order_by(Notification.created_at.desc())
    )
    notifs = result.scalars().all()
    return [
        {
            "id": n.id, "type": n.type, "message": n.message, "read": n.read,
            "createdAt": n.created_at.isoformat() if n.created_at else None,
        }
        for n in notifs
    ]


@router.get("/conversations")
async def get_conversations(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    sent_result = await db.execute(select(Message).where(Message.from_user_id == user.id))
    sent = sent_result.scalars().all()
    received_result = await db.execute(select(Message).where(Message.to_user_id == user.id))
    received = received_result.scalars().all()

    partner_ids: set[int] = set()
    for m in sent:
        partner_ids.add(m.to_user_id)
    for m in received:
        partner_ids.add(m.from_user_id)

    conversations = []
    for partner_id in partner_ids:
        partner_result = await db.execute(select(User).where(User.id == partner_id))
        partner = partner_result.scalar_one_or_none()
        if not partner:
            continue

        all_messages = sorted(
            [m for m in sent if m.to_user_id == partner_id] +
            [m for m in received if m.from_user_id == partner_id],
            key=lambda m: m.created_at or __import__("datetime").datetime.min,
            reverse=True,
        )
        last = all_messages[0] if all_messages else None
        unread_count = sum(1 for m in received if m.from_user_id == partner_id and not m.read)

        conversations.append({
            "userId": partner.id,
            "name": partner.name or partner.handle or partner.email,
            "handle": partner.handle or "",
            "avatar": partner.avatar or "🔥",
            "role": partner.role,
            "lastMessage": last.content if last else "",
            "lastMessageAt": last.created_at.isoformat() if last and last.created_at else "",
            "unreadCount": unread_count,
        })

    return sorted(conversations, key=lambda c: c["lastMessageAt"], reverse=True)


@router.get("/conversations/{partner_id}")
async def get_conversation(
    partner_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    partner_result = await db.execute(select(User).where(User.id == partner_id))
    partner = partner_result.scalar_one_or_none()
    if not partner:
        raise HTTPException(404, detail={"error": "User not found"})

    msgs_result = await db.execute(
        select(Message).where(
            or_(
                and_(Message.from_user_id == user.id, Message.to_user_id == partner_id),
                and_(Message.from_user_id == partner_id, Message.to_user_id == user.id),
            )
        )
    )
    msgs = sorted(msgs_result.scalars().all(), key=lambda m: m.created_at or __import__("datetime").datetime.min)

    msg_ids = [m.id for m in msgs]
    reactions_map: dict[int, dict] = {}
    if msg_ids:
        reactions_result = await db.execute(
            select(MessageReaction).where(MessageReaction.message_id.in_(msg_ids))
        )
        for r in reactions_result.scalars().all():
            if r.message_id not in reactions_map:
                reactions_map[r.message_id] = {}
            if r.emoji not in reactions_map[r.message_id]:
                reactions_map[r.message_id][r.emoji] = []
            reactions_map[r.message_id][r.emoji].append(r.user_id)

    return [
        {
            "id": m.id, "fromUserId": m.from_user_id, "toUserId": m.to_user_id,
            "content": m.content, "createdAt": m.created_at.isoformat() if m.created_at else None,
            "read": m.read, "reactions": reactions_map.get(m.id, {}),
        }
        for m in msgs
    ]


@router.post("/messages/{message_id}/react")
async def react_to_message(
    message_id: int,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    emoji = body.get("emoji")
    if not emoji:
        raise HTTPException(400, detail={"error": "Emoji required"})

    existing_result = await db.execute(
        select(MessageReaction).where(
            and_(MessageReaction.message_id == message_id, MessageReaction.user_id == user.id, MessageReaction.emoji == emoji)
        )
    )
    existing = existing_result.scalar_one_or_none()
    if existing:
        await db.delete(existing)
        await db.commit()
        return {"action": "removed"}
    else:
        db.add(MessageReaction(message_id=message_id, user_id=user.id, emoji=emoji))
        await db.commit()
        return {"action": "added"}


@router.put("/conversations/{partner_id}/read")
async def mark_messages_read(
    partner_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(
        update(Message).where(
            and_(Message.from_user_id == partner_id, Message.to_user_id == user.id)
        ).values(read=True)
    )
    await db.commit()
    return {"success": True}


@router.post("/messages")
async def send_message(
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    to_user_id = body.get("toUserId")
    content = (body.get("content") or "").strip()
    if not to_user_id or not content:
        raise HTTPException(400, detail={"error": "toUserId and content required"})

    target_result = await db.execute(select(User).where(User.id == int(to_user_id)))
    target = target_result.scalar_one_or_none()
    if not target:
        raise HTTPException(404, detail={"error": "User not found"})

    msg = Message(from_user_id=user.id, to_user_id=int(to_user_id), content=content)
    db.add(msg)
    await db.commit()
    await db.refresh(msg)

    try:
        from app.websocket.manager import sio
        await sio.emit("message:new", {
            "id": msg.id, "fromUserId": user.id, "toUserId": int(to_user_id), "content": content,
            "createdAt": msg.created_at.isoformat() if msg.created_at else None,
        }, room=f"user-{to_user_id}")
    except Exception:
        pass

    return {
        "id": msg.id, "fromUserId": msg.from_user_id, "toUserId": msg.to_user_id,
        "content": msg.content, "createdAt": msg.created_at.isoformat() if msg.created_at else None,
    }


@router.post("/users/:handle/follow")
async def follow_user(
    handle: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    target_result = await db.execute(select(User).where(User.handle == handle))
    target = target_result.scalar_one_or_none()
    if not target:
        raise HTTPException(404, detail={"error": "User not found"})
    if target.id == user.id:
        raise HTTPException(400, detail={"error": "Cannot follow yourself"})

    existing = await db.execute(
        select(Follow).where(and_(Follow.follower_id == user.id, Follow.following_id == target.id))
    )
    if existing.scalar_one_or_none():
        raise HTTPException(400, detail={"error": "Already following"})

    db.add(Follow(follower_id=user.id, following_id=target.id))
    await db.execute(
        update(User).where(User.id == user.id).values(following_count=User.following_count + 1)
    )
    await db.execute(
        update(User).where(User.id == target.id).values(followers_count=User.followers_count + 1)
    )
    await db.commit()
    return {"success": True}


@router.delete("/users/{handle}/follow")
async def unfollow_user(
    handle: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    target_result = await db.execute(select(User).where(User.handle == handle))
    target = target_result.scalar_one_or_none()
    if not target:
        raise HTTPException(404, detail={"error": "User not found"})

    result = await db.execute(
        select(Follow).where(and_(Follow.follower_id == user.id, Follow.following_id == target.id))
    )
    follow = result.scalar_one_or_none()
    if not follow:
        raise HTTPException(400, detail={"error": "Not following"})

    await db.delete(follow)
    await db.execute(
        update(User).where(User.id == user.id).values(following_count=func.greatest(0, User.following_count - 1))
    )
    await db.execute(
        update(User).where(User.id == target.id).values(followers_count=func.greatest(0, User.followers_count - 1))
    )
    await db.commit()
    return {"success": True}


@router.post("/complaints")
async def submit_complaint(
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    subject = body.get("subject", "").strip()
    description = body.get("description", "").strip()
    if not subject or not description:
        raise HTTPException(400, detail={"error": "Subject and description required"})

    complaint = Complaint(
        user_id=user.id, subject=subject, description=description,
        host_handle=body.get("hostHandle"), image_url=body.get("imageUrl"),
    )
    db.add(complaint)
    await db.commit()
    return {"success": True}


@router.post("/users/me/profile/setup")
async def setup_profile(
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    name = (body.get("name") or "").strip()
    handle = (body.get("handle") or "").strip()

    if not name or not handle:
        raise HTTPException(400, detail={"error": "Name and handle required"})

    if handle != user.handle:
        existing_result = await db.execute(select(User).where(and_(User.handle == handle, User.id != user.id)))
        if existing_result.scalar_one_or_none():
            raise HTTPException(409, detail={"error": "Handle already taken"})

    user.name = name
    user.handle = handle
    user.profile_setup = True

    if body.get("game"):
        user.game = body["game"]
    if body.get("avatar"):
        user.avatar = body["avatar"]
    if body.get("state"):
        user.state = body["state"]

    if not user.referral_code:
        padded_id = str(user.id).zfill(3)
        safe_handle = "".join(c for c in handle[:8] if c.isalnum())
        user.referral_code = f"Tx-{safe_handle}{padded_id}"

    await db.commit()
    await db.refresh(user)

    from app.routers.auth import _serialize_user
    return _serialize_user(user)
