from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, text
from app.database import get_db
from app.models.user import User, UserCosmetic
from app.core.auth import get_current_user

router = APIRouter()

STORE_ITEMS = [
    {"id": "frame-fire", "category": "frame", "name": "Fire Ring", "description": "Burn bright with a blazing orange frame", "emoji": "🔥", "cost": 50, "cssValue": "ring-2 ring-orange-500 ring-offset-2 ring-offset-background"},
    {"id": "frame-galaxy", "category": "frame", "name": "Galaxy Ring", "description": "Mysterious cosmic purple-blue border", "emoji": "🌌", "cost": 80, "cssValue": "ring-2 ring-purple-500 ring-offset-2 ring-offset-background"},
    {"id": "frame-gold", "category": "frame", "name": "Gold Ring", "description": "Show off your status with gleaming gold", "emoji": "✨", "cost": 100, "cssValue": "ring-2 ring-amber-400 ring-offset-2 ring-offset-background"},
    {"id": "frame-neon", "category": "frame", "name": "Neon Ring", "description": "Electric cyan glow that stands out", "emoji": "⚡", "cost": 120, "cssValue": "ring-2 ring-cyan-400 ring-offset-2 ring-offset-background"},
    {"id": "frame-legend", "category": "frame", "name": "Legend Aura", "description": "Red champion aura for true legends", "emoji": "👑", "cost": 200, "cssValue": "ring-2 ring-red-500 ring-offset-2 ring-offset-background shadow-[0_0_12px_2px_rgba(239,68,68,0.5)]"},
    {"id": "badge-warrior", "category": "badge", "name": "Warrior", "description": "For those who never back down", "emoji": "⚔️", "cost": 30, "cssValue": "⚔️"},
    {"id": "badge-ghost", "category": "badge", "name": "Ghost", "description": "Silent, deadly — impossible to catch", "emoji": "👻", "cost": 40, "cssValue": "👻"},
    {"id": "badge-champion", "category": "badge", "name": "Champion", "description": "Proven winner across multiple tourneys", "emoji": "🏆", "cost": 60, "cssValue": "🏆"},
    {"id": "badge-dragon", "category": "badge", "name": "Dragon", "description": "Rare prestige badge for elite players", "emoji": "🐲", "cost": 80, "cssValue": "🐲"},
    {"id": "badge-legend", "category": "badge", "name": "Legend", "description": "The highest badge — for the chosen few", "emoji": "👑", "cost": 100, "cssValue": "👑"},
    {"id": "color-purple", "category": "handle_color", "name": "Purple", "description": "Vibrant royal purple handle", "emoji": "💜", "cost": 40, "cssValue": "text-purple-400"},
    {"id": "color-red", "category": "handle_color", "name": "Red", "description": "Bold danger-red handle", "emoji": "❤️", "cost": 50, "cssValue": "text-red-400"},
    {"id": "color-green", "category": "handle_color", "name": "Green", "description": "Toxic neon-green handle", "emoji": "💚", "cost": 50, "cssValue": "text-green-400"},
    {"id": "color-cyan", "category": "handle_color", "name": "Cyan", "description": "Ice-cold electric cyan handle", "emoji": "🩵", "cost": 60, "cssValue": "text-cyan-400"},
    {"id": "color-gold", "category": "handle_color", "name": "Gold", "description": "Prestigious gold handle color", "emoji": "💛", "cost": 70, "cssValue": "text-amber-400"},
    {"id": "banner-rainfall", "category": "banner_animation", "name": "Rain", "description": "Realistic water rain drops falling across your banner", "emoji": "🌧️", "cost": 90, "cssValue": "rainfall"},
    {"id": "banner-firestorm", "category": "banner_animation", "name": "Firestorm", "description": "Blazing fire waves and ember particles for your banner", "emoji": "🔥", "cost": 120, "cssValue": "firestorm"},
    {"id": "banner-star-night", "category": "banner_animation", "name": "Starry Snowfall", "description": "Galaxy night sky with drifting snow and stars", "emoji": "🌌", "cost": 140, "cssValue": "star-night"},
    {"id": "banner-night-stars", "category": "banner_animation", "name": "Night Stars", "description": "Deep night sky with twinkling stars shimmering across your banner", "emoji": "⭐", "cost": 150, "cssValue": "night-stars"},
]

ITEM_MAP = {item["id"]: item for item in STORE_ITEMS}


@router.get("/store/items")
async def get_store_items(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    owned_result = await db.execute(
        select(UserCosmetic.item_id).where(UserCosmetic.user_id == user.id)
    )
    owned_set = {row[0] for row in owned_result.fetchall()}

    is_early_bird = user.early_bird or False
    all_item_ids = [i["id"] for i in STORE_ITEMS]

    return {
        "items": STORE_ITEMS,
        "owned": all_item_ids if is_early_bird else list(owned_set),
        "isEarlyBird": is_early_bird,
        "equipped": {
            "frame": user.equipped_frame,
            "badge": user.equipped_badge,
            "handle_color": user.equipped_handle_color,
            "banner_animation": user.profile_animation,
        },
    }


@router.post("/store/buy/{item_id}")
async def buy_item(
    item_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    item = ITEM_MAP.get(item_id)
    if not item:
        raise HTTPException(404, detail={"error": "Item not found"})

    existing = await db.execute(
        select(UserCosmetic).where(and_(UserCosmetic.user_id == user.id, UserCosmetic.item_id == item_id))
    )
    if existing.scalar_one_or_none():
        raise HTTPException(400, detail={"error": "You already own this item"})

    if user.early_bird:
        db.add(UserCosmetic(user_id=user.id, item_id=item["id"], category=item["category"]))
        await db.commit()
        return {"success": True, "message": f"{item['name']} unlocked for free! (Early Bird perk 🐣)", "item": item}

    current_balance = float(user.balance or 0)
    if current_balance < item["cost"]:
        raise HTTPException(400, detail={"error": f"Not enough TournaX Coins. You need {item['cost']}, you have {int(current_balance)}."})

    result = await db.execute(
        text("UPDATE users SET balance = balance - :cost WHERE id = :uid AND balance >= :cost RETURNING balance"),
        {"cost": item["cost"], "uid": user.id},
    )
    if not result.fetchone():
        raise HTTPException(400, detail={"error": "Insufficient balance"})

    db.add(UserCosmetic(user_id=user.id, item_id=item["id"], category=item["category"]))
    await db.commit()
    return {"success": True, "message": f"Purchased {item['name']}!", "item": item}


@router.post("/store/equip/{item_id}")
async def equip_item(
    item_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    item = ITEM_MAP.get(item_id)
    if not item:
        raise HTTPException(404, detail={"error": "Item not found"})

    if not user.early_bird:
        owned = await db.execute(
            select(UserCosmetic).where(and_(UserCosmetic.user_id == user.id, UserCosmetic.item_id == item_id))
        )
        if not owned.scalar_one_or_none():
            raise HTTPException(403, detail={"error": "You don't own this item"})

    if item["category"] == "frame":
        user.equipped_frame = item_id
    elif item["category"] == "badge":
        user.equipped_badge = item_id
    elif item["category"] == "handle_color":
        user.equipped_handle_color = item_id
    elif item["category"] == "banner_animation":
        user.profile_animation = item["cssValue"]

    await db.commit()
    return {"success": True, "message": f"Equipped {item['name']}!"}


@router.post("/store/unequip/{category}")
async def unequip_item(
    category: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if category == "frame":
        user.equipped_frame = None
    elif category == "badge":
        user.equipped_badge = None
    elif category == "handle_color":
        user.equipped_handle_color = None
    elif category == "banner_animation":
        user.profile_animation = None
    await db.commit()
    return {"success": True}
