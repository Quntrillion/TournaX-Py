import re
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, delete, func, text
from typing import Optional
from app.database import get_db
from app.models.user import User
from app.models.social import Post, PostLike, PostComment, PostMention
from app.core.auth import get_current_user

router = APIRouter()

POST_COST_SILVER = 10


def extract_mentions(caption: Optional[str]) -> list[str]:
    if not caption:
        return []
    handles = re.findall(r"@([a-zA-Z0-9_]+)", caption)
    return list({h.lower() for h in handles})


async def enrich_posts(posts: list[dict], current_user_id: int, db: AsyncSession) -> list[dict]:
    result = []
    for post in posts:
        likes_result = await db.execute(
            select(func.count()).select_from(PostLike).where(PostLike.post_id == post["id"])
        )
        likes_count = likes_result.scalar() or 0

        comments_result = await db.execute(
            select(func.count()).select_from(PostComment).where(PostComment.post_id == post["id"])
        )
        comments_count = comments_result.scalar() or 0

        is_liked = False
        if current_user_id:
            like_result = await db.execute(
                select(PostLike).where(and_(PostLike.post_id == post["id"], PostLike.user_id == current_user_id))
            )
            is_liked = like_result.scalar_one_or_none() is not None

        mentions_result = await db.execute(
            select(PostMention, User.handle).join(User, PostMention.mentioned_user_id == User.id)
            .where(PostMention.post_id == post["id"])
        )
        mention_rows = mentions_result.fetchall()
        mentioned_handles = [row[1] for row in mention_rows if row[1]]

        result.append({
            **post,
            "likesCount": likes_count,
            "commentsCount": comments_count,
            "isLiked": is_liked,
            "mentionedHandles": mentioned_handles,
        })
    return result


@router.get("/posts")
async def list_posts(
    limit: int = Query(20, le=50),
    offset: int = Query(0, ge=0),
    userId: Optional[int] = Query(None),
    mediaType: Optional[str] = Query(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    query = (
        select(
            Post.id, Post.user_id, Post.image_url, Post.media_type, Post.caption, Post.created_at,
            User.name.label("userName"), User.handle.label("userHandle"), User.avatar.label("userAvatar"),
        )
        .join(User, Post.user_id == User.id, isouter=True)
        .order_by(Post.created_at.desc())
        .limit(limit)
        .offset(offset)
    )

    if userId:
        query = query.where(Post.user_id == userId)
    if mediaType:
        query = query.where(Post.media_type == mediaType)

    result = await db.execute(query)
    rows = result.mappings().all()
    posts = [
        {
            "id": r["id"], "userId": r["user_id"], "imageUrl": r["image_url"],
            "mediaType": r["media_type"], "caption": r["caption"],
            "createdAt": r["created_at"].isoformat() if r["created_at"] else None,
            "userName": r["userName"], "userHandle": r["userHandle"], "userAvatar": r["userAvatar"],
        }
        for r in rows
    ]
    return await enrich_posts(posts, user.id, db)


@router.get("/posts/mentions")
async def posts_mentioning_me(
    limit: int = Query(20, le=50),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    mention_rows = await db.execute(
        select(PostMention.post_id).where(PostMention.mentioned_user_id == user.id)
    )
    post_ids = [row[0] for row in mention_rows.fetchall()]
    if not post_ids:
        return []

    result = await db.execute(
        select(
            Post.id, Post.user_id, Post.image_url, Post.media_type, Post.caption, Post.created_at,
            User.name.label("userName"), User.handle.label("userHandle"), User.avatar.label("userAvatar"),
        )
        .join(User, Post.user_id == User.id, isouter=True)
        .where(Post.id.in_(post_ids))
        .order_by(Post.created_at.desc())
        .limit(limit)
    )
    rows = result.mappings().all()
    posts = [
        {
            "id": r["id"], "userId": r["user_id"], "imageUrl": r["image_url"],
            "mediaType": r["media_type"], "caption": r["caption"],
            "createdAt": r["created_at"].isoformat() if r["created_at"] else None,
            "userName": r["userName"], "userHandle": r["userHandle"], "userAvatar": r["userAvatar"],
        }
        for r in rows
    ]
    return await enrich_posts(posts, user.id, db)


@router.post("/posts")
async def create_post(
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if user.role != "player":
        raise HTTPException(403, detail={"error": "Only players can post"})

    image_url = body.get("imageUrl")
    if not image_url:
        raise HTTPException(400, detail={"error": "imageUrl is required"})

    media_type_raw = body.get("mediaType", "image")
    if media_type_raw == "clip":
        media_type = "clip"
    elif media_type_raw == "stream":
        media_type = "stream"
    else:
        media_type = "image"

    caption = str(body["caption"]).strip() if body.get("caption") else None
    mention_handles = extract_mentions(caption)
    is_stream = media_type == "stream"

    if not is_stream:
        current_silver = user.silver_coins or 0
        if current_silver < POST_COST_SILVER:
            raise HTTPException(400, detail={"error": f"You need {POST_COST_SILVER} Silver Coins to post. You have {current_silver}."})

        deduct = await db.execute(
            text("UPDATE users SET silver_coins = silver_coins - :cost WHERE id = :uid AND silver_coins >= :cost RETURNING silver_coins"),
            {"cost": POST_COST_SILVER, "uid": user.id},
        )
        if not deduct.fetchone():
            raise HTTPException(400, detail={"error": "Insufficient silver coins"})

    post = Post(user_id=user.id, image_url=str(image_url).strip(), media_type=media_type, caption=caption)
    db.add(post)
    await db.flush()

    if mention_handles:
        result = await db.execute(
            select(User.id).where(func.lower(User.handle).in_(mention_handles))
        )
        mentioned_ids = [row[0] for row in result.fetchall() if row[0] != user.id]
        for uid in mentioned_ids:
            db.add(PostMention(post_id=post.id, mentioned_user_id=uid))

    await db.commit()
    return {"success": True, "message": "Stream shared!" if is_stream else f"Post shared! {POST_COST_SILVER} Silver Coins deducted."}


@router.delete("/posts/{post_id}")
async def delete_post(
    post_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Post).where(Post.id == post_id))
    post = result.scalar_one_or_none()
    if not post:
        raise HTTPException(404, detail={"error": "Post not found"})
    if post.user_id != user.id and user.role != "admin":
        raise HTTPException(403, detail={"error": "Not authorized to delete this post"})

    await db.execute(delete(PostMention).where(PostMention.post_id == post_id))
    await db.execute(delete(PostComment).where(PostComment.post_id == post_id))
    await db.execute(delete(PostLike).where(PostLike.post_id == post_id))
    await db.delete(post)
    await db.commit()
    return {"success": True}


@router.post("/posts/{post_id}/like")
async def toggle_like(
    post_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PostLike).where(and_(PostLike.post_id == post_id, PostLike.user_id == user.id))
    )
    existing = result.scalar_one_or_none()
    if existing:
        await db.delete(existing)
        await db.commit()
        return {"liked": False}
    else:
        db.add(PostLike(post_id=post_id, user_id=user.id))
        await db.commit()
        return {"liked": True}


@router.get("/posts/{post_id}/comments")
async def get_comments(
    post_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(
            PostComment.id, PostComment.post_id, PostComment.user_id,
            PostComment.content, PostComment.created_at,
            User.name.label("userName"), User.handle.label("userHandle"), User.avatar.label("userAvatar"),
        )
        .join(User, PostComment.user_id == User.id, isouter=True)
        .where(PostComment.post_id == post_id)
        .order_by(PostComment.created_at)
    )
    rows = result.mappings().all()
    return [
        {
            "id": r["id"], "postId": r["post_id"], "userId": r["user_id"], "content": r["content"],
            "createdAt": r["created_at"].isoformat() if r["created_at"] else None,
            "userName": r["userName"], "userHandle": r["userHandle"], "userAvatar": r["userAvatar"],
        }
        for r in rows
    ]


@router.post("/posts/{post_id}/comments")
async def add_comment(
    post_id: int,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    content = (body.get("content") or "").strip()
    if not content:
        raise HTTPException(400, detail={"error": "Content is required"})

    comment = PostComment(post_id=post_id, user_id=user.id, content=content)
    db.add(comment)
    await db.commit()
    await db.refresh(comment)
    return {
        "id": comment.id, "postId": comment.post_id, "userId": comment.user_id,
        "content": comment.content,
        "createdAt": comment.created_at.isoformat() if comment.created_at else None,
        "userName": user.name, "userHandle": user.handle, "userAvatar": user.avatar,
    }
