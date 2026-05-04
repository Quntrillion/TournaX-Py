from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_db
from app.models.store import Game, GameMode
from app.models.user import User
from app.core.auth import require_admin

router = APIRouter()


async def serialize_game(game: Game, db: AsyncSession) -> dict:
    result = await db.execute(select(GameMode).where(GameMode.game_id == game.id))
    modes = result.scalars().all()
    return {
        "id": game.id,
        "name": game.name,
        "modes": [{"id": m.id, "name": m.name, "teamSize": m.team_size} for m in modes],
    }


@router.get("/games")
async def get_games(
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Game))
    games = result.scalars().all()
    serialized = [await serialize_game(g, db) for g in games]
    return serialized


@router.post("/admin/games")
async def create_game(
    body: dict,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    name = body.get("name")
    if not name:
        raise HTTPException(400, detail={"error": "Game name required"})
    existing = await db.execute(select(Game).where(Game.name == name))
    if existing.scalar_one_or_none():
        raise HTTPException(400, detail={"error": "Game already exists"})
    game = Game(name=name)
    db.add(game)
    await db.commit()
    await db.refresh(game)
    return await serialize_game(game, db)


@router.delete("/admin/games/{game_id}")
async def delete_game(
    game_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import delete
    await db.execute(delete(GameMode).where(GameMode.game_id == game_id))
    await db.execute(delete(Game).where(Game.id == game_id))
    await db.commit()
    return {"success": True}


@router.post("/admin/games/{game_id}/modes")
async def add_game_mode(
    game_id: int,
    body: dict,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    name = body.get("name")
    if not name:
        raise HTTPException(400, detail={"error": "Mode name required"})
    team_size = int(body.get("teamSize", 1) or 1)
    mode = GameMode(game_id=game_id, name=name, team_size=team_size)
    db.add(mode)
    await db.commit()
    await db.refresh(mode)
    return {"id": mode.id, "name": mode.name, "teamSize": mode.team_size}


@router.delete("/admin/games/{game_id}/modes/{mode_id}")
async def delete_game_mode(
    game_id: int,
    mode_id: int,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import delete
    await db.execute(delete(GameMode).where(GameMode.id == mode_id))
    await db.commit()
    return {"success": True}
