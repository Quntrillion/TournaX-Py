from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, delete
from datetime import datetime, timedelta, timezone
from app.database import get_db
from app.models.user import User
from app.models.group import Group, GroupMember, GroupMessage, GroupJoinRequest
from app.core.auth import get_current_user

router = APIRouter()

PLAYER_RETENTION_DEFAULT = 3
PLAYER_RETENTION_MAX = 7
HOST_RETENTION_DEFAULT = 1
HOST_RETENTION_MAX = 2


def retention_cutoff(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


@router.post("/groups")
async def create_group(
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    name = (body.get("name") or "").strip()
    if not name:
        raise HTTPException(400, detail={"error": "Group name required"})

    avatar = body.get("avatar")
    is_public = bool(body.get("isPublic", False))

    if user.role == "host":
        existing = await db.execute(
            select(Group).where(and_(Group.created_by == user.id, Group.type == "host"))
        )
        if existing.scalar_one_or_none():
            raise HTTPException(400, detail={"error": "You already have a group. Hosts can only create one group."})
        group = Group(
            name=name, avatar=avatar or "🎮", type="host",
            created_by=user.id, max_members=None,
            message_retention_days=HOST_RETENTION_DEFAULT, is_public=is_public,
        )
        db.add(group)
        await db.flush()
        db.add(GroupMember(group_id=group.id, user_id=user.id))
        await db.commit()
        await db.refresh(group)
        return _serialize_group(group)

    elif user.role == "player":
        existing = await db.execute(
            select(Group).where(and_(Group.created_by == user.id, Group.type == "player"))
        )
        if len(existing.scalars().all()) >= 5:
            raise HTTPException(400, detail={"error": "You have reached the maximum limit of 5 groups."})
        group = Group(
            name=name, avatar=avatar or "⚔️", type="player",
            created_by=user.id, max_members=10,
            message_retention_days=PLAYER_RETENTION_DEFAULT, is_public=is_public,
        )
        db.add(group)
        await db.flush()
        db.add(GroupMember(group_id=group.id, user_id=user.id))
        await db.commit()
        await db.refresh(group)
        return _serialize_group(group)

    else:
        raise HTTPException(403, detail={"error": "Only players and hosts can create groups"})


def _serialize_group(g: Group) -> dict:
    return {
        "id": g.id, "name": g.name, "avatar": g.avatar, "type": g.type,
        "createdBy": g.created_by, "maxMembers": g.max_members,
        "messageRetentionDays": g.message_retention_days, "isPublic": g.is_public,
        "createdAt": g.created_at.isoformat() if g.created_at else None,
    }


@router.get("/groups/discover")
async def discover_groups(
    search: str = None,
    page: int = 1,
    limit: int = 12,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    all_groups_result = await db.execute(select(Group).where(Group.is_public == True))
    all_groups = all_groups_result.scalars().all()

    if search:
        all_groups = [g for g in all_groups if search.lower() in g.name.lower()]

    my_memberships = await db.execute(select(GroupMember).where(GroupMember.user_id == user.id))
    my_group_ids = {m.group_id for m in my_memberships.scalars().all()}

    page_num = max(1, page)
    page_size = min(20, max(1, limit))
    offset = (page_num - 1) * page_size
    paginated = all_groups[offset:offset + page_size]

    result = []
    for group in paginated:
        members_result = await db.execute(select(GroupMember).where(GroupMember.group_id == group.id))
        members = members_result.scalars().all()
        result.append({
            "id": group.id, "name": group.name, "avatar": group.avatar,
            "type": group.type, "createdBy": group.created_by,
            "maxMembers": group.max_members, "isPublic": group.is_public,
            "memberCount": len(members), "isMember": group.id in my_group_ids,
        })

    return {
        "groups": result, "total": len(all_groups), "page": page_num,
        "totalPages": (len(all_groups) + page_size - 1) // page_size,
        "hasMore": offset + page_size < len(all_groups),
    }


@router.get("/groups/by-host/{host_id}")
async def get_group_by_host(host_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Group).where(and_(Group.created_by == host_id, Group.type == "host"))
    )
    group = result.scalar_one_or_none()
    if not group:
        return None
    members_result = await db.execute(select(GroupMember).where(GroupMember.group_id == group.id))
    member_count = len(members_result.scalars().all())
    return {"id": group.id, "name": group.name, "avatar": group.avatar, "memberCount": member_count, "isPublic": group.is_public}


@router.get("/groups")
async def list_my_groups(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    memberships_result = await db.execute(select(GroupMember).where(GroupMember.user_id == user.id))
    memberships = memberships_result.scalars().all()

    groups = []
    for m in memberships:
        group_result = await db.execute(select(Group).where(Group.id == m.group_id))
        group = group_result.scalar_one_or_none()
        if not group or group.type == "match":
            continue

        members_result = await db.execute(select(GroupMember).where(GroupMember.group_id == group.id))
        member_count = len(members_result.scalars().all())

        cutoff = retention_cutoff(group.message_retention_days)
        msgs_result = await db.execute(
            select(GroupMessage).where(
                and_(GroupMessage.group_id == group.id, GroupMessage.created_at >= cutoff)
            )
        )
        all_msgs = sorted(msgs_result.scalars().all(), key=lambda x: x.created_at or datetime.min, reverse=True)

        groups.append({
            "id": group.id, "name": group.name, "avatar": group.avatar, "type": group.type,
            "createdBy": group.created_by, "maxMembers": group.max_members,
            "messageRetentionDays": group.message_retention_days, "isPublic": group.is_public,
            "memberCount": member_count,
            "lastMessage": all_msgs[0].content if all_msgs else "",
            "lastMessageAt": (all_msgs[0].created_at.isoformat() if all_msgs and all_msgs[0].created_at
                              else (group.created_at.isoformat() if group.created_at else "")),
        })

    return groups


@router.get("/groups/{group_id}")
async def get_group(
    group_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Group).where(Group.id == group_id))
    group = result.scalar_one_or_none()
    if not group:
        raise HTTPException(404, detail={"error": "Group not found"})

    members_result = await db.execute(select(GroupMember).where(GroupMember.group_id == group_id))
    member_rows = members_result.scalars().all()
    is_member = any(m.user_id == user.id for m in member_rows)

    if not is_member:
        join_req_result = await db.execute(
            select(GroupJoinRequest).where(
                and_(GroupJoinRequest.group_id == group_id, GroupJoinRequest.user_id == user.id)
            )
        )
        join_req = join_req_result.scalar_one_or_none()

        return {
            "id": group.id, "name": group.name, "avatar": group.avatar, "type": group.type,
            "createdBy": group.created_by, "maxMembers": group.max_members,
            "messageRetentionDays": group.message_retention_days, "isPublic": group.is_public,
            "isMember": False, "memberCount": len(member_rows), "members": [],
            "requestStatus": join_req.status if join_req else None,
        }

    members = []
    for m in member_rows:
        u_result = await db.execute(select(User).where(User.id == m.user_id))
        u = u_result.scalar_one_or_none()
        if u:
            members.append({"id": u.id, "name": u.name, "handle": u.handle, "avatar": u.avatar, "role": u.role})

    pending_result = await db.execute(
        select(GroupJoinRequest).where(
            and_(GroupJoinRequest.group_id == group_id, GroupJoinRequest.status == "pending")
        )
    )
    pending_count = len(pending_result.scalars().all())

    return {
        "id": group.id, "name": group.name, "avatar": group.avatar, "type": group.type,
        "createdBy": group.created_by, "maxMembers": group.max_members,
        "messageRetentionDays": group.message_retention_days, "isPublic": group.is_public,
        "isMember": True, "memberCount": len(member_rows), "members": members,
        "pendingRequestCount": pending_count,
    }


@router.post("/groups/{group_id}/join")
async def join_group(
    group_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Group).where(Group.id == group_id))
    group = result.scalar_one_or_none()
    if not group:
        raise HTTPException(404, detail={"error": "Group not found"})

    members_result = await db.execute(select(GroupMember).where(GroupMember.group_id == group_id))
    member_rows = members_result.scalars().all()

    if any(m.user_id == user.id for m in member_rows):
        raise HTTPException(400, detail={"error": "Already a member"})

    if group.is_public:
        if group.max_members and len(member_rows) >= group.max_members:
            raise HTTPException(400, detail={"error": f"Group is full (max {group.max_members} members)"})
        db.add(GroupMember(group_id=group_id, user_id=user.id))
        await db.commit()
        return {"success": True, "joined": True}
    else:
        existing_req = await db.execute(
            select(GroupJoinRequest).where(
                and_(GroupJoinRequest.group_id == group_id, GroupJoinRequest.user_id == user.id)
            )
        )
        req = existing_req.scalar_one_or_none()
        if req:
            if req.status == "pending":
                raise HTTPException(400, detail={"error": "You already have a pending request"})
            req.status = "pending"
        else:
            db.add(GroupJoinRequest(group_id=group_id, user_id=user.id, status="pending"))
        await db.commit()
        return {"success": True, "joined": False, "requested": True}


@router.get("/groups/{group_id}/requests")
async def get_join_requests(
    group_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Group).where(Group.id == group_id))
    group = result.scalar_one_or_none()
    if not group:
        raise HTTPException(404, detail={"error": "Group not found"})
    if group.created_by != user.id:
        raise HTTPException(403, detail={"error": "Only the group creator can view requests"})

    requests_result = await db.execute(
        select(GroupJoinRequest).where(
            and_(GroupJoinRequest.group_id == group_id, GroupJoinRequest.status == "pending")
        )
    )
    requests = requests_result.scalars().all()

    result_list = []
    for r in requests:
        u_result = await db.execute(select(User).where(User.id == r.user_id))
        u = u_result.scalar_one_or_none()
        if u:
            result_list.append({
                "id": r.id, "userId": r.user_id, "name": u.name, "handle": u.handle,
                "avatar": u.avatar, "createdAt": r.created_at.isoformat() if r.created_at else None,
            })

    return result_list


@router.put("/groups/{group_id}/requests/{request_id}")
async def handle_join_request(
    group_id: int,
    request_id: int,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    action = body.get("action")
    if action not in ("approve", "reject"):
        raise HTTPException(400, detail={"error": "action must be 'approve' or 'reject'"})

    result = await db.execute(select(Group).where(Group.id == group_id))
    group = result.scalar_one_or_none()
    if not group:
        raise HTTPException(404, detail={"error": "Group not found"})
    if group.created_by != user.id:
        raise HTTPException(403, detail={"error": "Only the group creator can manage requests"})

    req_result = await db.execute(
        select(GroupJoinRequest).where(
            and_(GroupJoinRequest.id == request_id, GroupJoinRequest.group_id == group_id)
        )
    )
    req = req_result.scalar_one_or_none()
    if not req:
        raise HTTPException(404, detail={"error": "Request not found"})

    if action == "approve":
        members_result = await db.execute(select(GroupMember).where(GroupMember.group_id == group_id))
        member_rows = members_result.scalars().all()
        if group.max_members and len(member_rows) >= group.max_members:
            raise HTTPException(400, detail={"error": f"Group is full (max {group.max_members} members)"})
        if not any(m.user_id == req.user_id for m in member_rows):
            db.add(GroupMember(group_id=group_id, user_id=req.user_id))
        req.status = "approved"
    else:
        req.status = "rejected"

    await db.commit()
    return {"success": True, "action": action + "d"}


@router.put("/groups/{group_id}/settings")
async def update_group_settings(
    group_id: int,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Group).where(Group.id == group_id))
    group = result.scalar_one_or_none()
    if not group:
        raise HTTPException(404, detail={"error": "Group not found"})
    if group.created_by != user.id:
        raise HTTPException(403, detail={"error": "Only the group creator can change settings"})

    updates = {}
    if "name" in body:
        trimmed = str(body["name"]).strip()
        if not trimmed:
            raise HTTPException(400, detail={"error": "Group name cannot be empty"})
        if len(trimmed) > 50:
            raise HTTPException(400, detail={"error": "Group name too long (max 50 characters)"})
        group.name = trimmed
        updates["name"] = trimmed

    if "messageRetentionDays" in body:
        days = int(body["messageRetentionDays"])
        max_days = HOST_RETENTION_MAX if group.type == "host" else PLAYER_RETENTION_MAX
        if days < 1 or days > max_days:
            raise HTTPException(400, detail={"error": f"Retention must be between 1 and {max_days} days"})
        group.message_retention_days = days
        updates["messageRetentionDays"] = days

    if "isPublic" in body:
        group.is_public = bool(body["isPublic"])
        updates["isPublic"] = group.is_public

    if "avatar" in body:
        trimmed = str(body["avatar"]).strip()
        if not trimmed:
            raise HTTPException(400, detail={"error": "Avatar cannot be empty"})
        group.avatar = trimmed
        updates["avatar"] = trimmed

    if not updates:
        raise HTTPException(400, detail={"error": "No valid settings provided"})

    await db.commit()
    return {"success": True, **updates}


@router.post("/groups/{group_id}/members")
async def add_group_member(
    group_id: int,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    handle = body.get("handle")
    if not handle:
        raise HTTPException(400, detail={"error": "handle required"})

    result = await db.execute(select(Group).where(Group.id == group_id))
    group = result.scalar_one_or_none()
    if not group:
        raise HTTPException(404, detail={"error": "Group not found"})
    if group.created_by != user.id:
        raise HTTPException(403, detail={"error": "Only the group creator can add members"})

    members_result = await db.execute(select(GroupMember).where(GroupMember.group_id == group_id))
    current_members = members_result.scalars().all()
    if group.max_members and len(current_members) >= group.max_members:
        raise HTTPException(400, detail={"error": f"This group is full (max {group.max_members} members)"})

    target_result = await db.execute(select(User).where(User.handle == handle))
    target = target_result.scalar_one_or_none()
    if not target:
        raise HTTPException(404, detail={"error": "User not found"})
    if target.role != "player":
        raise HTTPException(400, detail={"error": "Only players can be added to groups"})
    if any(m.user_id == target.id for m in current_members):
        raise HTTPException(400, detail={"error": "User is already a member"})

    db.add(GroupMember(group_id=group_id, user_id=target.id))
    await db.commit()
    return {"success": True}


@router.delete("/groups/{group_id}/members/{target_user_id}")
async def remove_group_member(
    group_id: int,
    target_user_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Group).where(Group.id == group_id))
    group = result.scalar_one_or_none()
    if not group:
        raise HTTPException(404, detail={"error": "Group not found"})
    if group.created_by != user.id and user.id != target_user_id:
        raise HTTPException(403, detail={"error": "Not allowed"})
    if target_user_id == group.created_by:
        raise HTTPException(400, detail={"error": "Cannot remove the group creator"})

    await db.execute(
        delete(GroupMember).where(
            and_(GroupMember.group_id == group_id, GroupMember.user_id == target_user_id)
        )
    )
    await db.commit()
    return {"success": True}


@router.get("/groups/{group_id}/messages")
async def get_group_messages(
    group_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    is_member_result = await db.execute(
        select(GroupMember).where(
            and_(GroupMember.group_id == group_id, GroupMember.user_id == user.id)
        )
    )
    if not is_member_result.scalar_one_or_none():
        raise HTTPException(403, detail={"error": "Not a member"})

    result = await db.execute(select(Group).where(Group.id == group_id))
    group = result.scalar_one_or_none()
    if not group:
        raise HTTPException(404, detail={"error": "Group not found"})

    cutoff = retention_cutoff(group.message_retention_days)
    msgs_result = await db.execute(
        select(GroupMessage).where(
            and_(GroupMessage.group_id == group_id, GroupMessage.created_at >= cutoff)
        )
    )
    msgs = sorted(msgs_result.scalars().all(), key=lambda m: m.created_at or datetime.min)

    result_list = []
    for m in msgs:
        sender_result = await db.execute(select(User).where(User.id == m.from_user_id))
        sender = sender_result.scalar_one_or_none()
        result_list.append({
            "id": m.id, "groupId": m.group_id, "fromUserId": m.from_user_id,
            "senderName": (sender.name or sender.handle or "Unknown") if sender else "Unknown",
            "senderHandle": (sender.handle or "") if sender else "",
            "senderAvatar": (sender.avatar or "🔥") if sender else "🔥",
            "content": m.content,
            "createdAt": m.created_at.isoformat() if m.created_at else None,
        })

    return result_list


@router.post("/groups/{group_id}/messages")
async def send_group_message(
    group_id: int,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    content = (body.get("content") or "").strip()
    if not content:
        raise HTTPException(400, detail={"error": "content required"})

    result = await db.execute(select(Group).where(Group.id == group_id))
    group = result.scalar_one_or_none()
    if not group:
        raise HTTPException(404, detail={"error": "Group not found"})

    is_member_result = await db.execute(
        select(GroupMember).where(
            and_(GroupMember.group_id == group_id, GroupMember.user_id == user.id)
        )
    )
    if not is_member_result.scalar_one_or_none():
        raise HTTPException(403, detail={"error": "Not a member"})

    if group.type == "host" and user.id != group.created_by:
        raise HTTPException(403, detail={"error": "Only the host can send messages in this group"})

    msg = GroupMessage(group_id=group_id, from_user_id=user.id, content=content)
    db.add(msg)
    await db.commit()
    await db.refresh(msg)

    try:
        from app.websocket.manager import sio
        await sio.emit("group:message", {
            "id": msg.id, "groupId": group_id, "fromUserId": user.id,
            "senderName": user.name or user.handle or "",
            "senderHandle": user.handle or "", "senderAvatar": user.avatar or "🔥",
            "content": msg.content, "createdAt": msg.created_at.isoformat() if msg.created_at else None,
        }, room=f"group-{group_id}")
    except Exception:
        pass

    return {"success": True}
