from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, text, and_, case
from typing import Optional
from app.database import get_db
from app.models.user import User
from app.models.match import Match, MatchParticipant
from app.core.auth import get_current_user

router = APIRouter()


@router.get("/leaderboard")
async def get_leaderboard(
    game: Optional[str] = Query(None),
    type: str = Query("wins"),
    timeframe: str = Query("all"),
    scope: str = Query("national"),
    state: Optional[str] = Query(None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from datetime import datetime, timedelta, timezone
    from sqlalchemy import literal_column

    week_ago = datetime.now(timezone.utc) - timedelta(days=7)

    match_conditions = [Match.status == "completed"]
    if game and game != "all":
        match_conditions.append(Match.game == game)
    if timeframe == "week":
        match_conditions.append(Match.created_at >= week_ago)

    if match_conditions:
        match_result = await db.execute(
            select(Match.id).where(and_(*match_conditions))
        )
        match_ids = [row[0] for row in match_result.fetchall()]
        if not match_ids and (game or timeframe == "week"):
            return []
    else:
        match_ids = None

    user_conditions = [User.role == "player"]
    if scope == "state" and state:
        user_conditions.append(User.state == state)

    if type in ("trust", "elo"):
        order_col = User.elo if type == "elo" else User.trust_score
        result = await db.execute(
            select(User)
            .where(and_(*user_conditions))
            .order_by(order_col.desc())
            .limit(50)
        )
        rows = result.scalars().all()
        return [
            {
                "id": u.id,
                "name": u.name,
                "handle": u.handle,
                "avatar": u.avatar or "🔥",
                "game": u.game,
                "state": u.state,
                "city": u.city,
                "trustScore": u.trust_score,
                "trustTier": u.trust_tier,
                "elo": u.elo,
                "eloTier": u.elo_tier,
                "totalMatches": u.paid_matches_played or 0,
                "wins": u.tournament_wins or 0,
                "totalEarnings": 0,
                "rank": i + 1,
            }
            for i, u in enumerate(rows)
        ]

    if match_ids is not None:
        participation_condition = and_(
            MatchParticipant.user_id == User.id,
            MatchParticipant.match_id.in_(match_ids),
        )
    else:
        participation_condition = MatchParticipant.user_id == User.id

    result = await db.execute(
        select(
            User.id,
            User.name,
            User.handle,
            User.avatar,
            User.game,
            User.state,
            User.city,
            User.trust_score,
            User.trust_tier,
            User.elo,
            User.elo_tier,
            func.count(MatchParticipant.id).label("total_matches"),
            func.count(case((MatchParticipant.rank == 1, 1))).label("wins"),
            func.coalesce(func.sum(MatchParticipant.reward.cast(text("numeric"))), 0).label("total_earnings"),
        )
        .select_from(User)
        .outerjoin(MatchParticipant, participation_condition)
        .where(and_(*user_conditions))
        .group_by(
            User.id, User.name, User.handle, User.avatar, User.game,
            User.state, User.city, User.trust_score, User.trust_tier,
            User.elo, User.elo_tier,
        )
    )
    rows = result.fetchall()

    if type == "earnings":
        sorted_rows = sorted(rows, key=lambda r: float(r.total_earnings or 0), reverse=True)
    elif type == "matches":
        sorted_rows = sorted(rows, key=lambda r: r.total_matches or 0, reverse=True)
    else:
        sorted_rows = sorted(rows, key=lambda r: r.wins or 0, reverse=True)

    return [
        {
            "id": r.id,
            "name": r.name,
            "handle": r.handle,
            "avatar": r.avatar or "🔥",
            "game": r.game,
            "state": r.state,
            "city": r.city,
            "trustScore": r.trust_score,
            "trustTier": r.trust_tier,
            "elo": r.elo,
            "eloTier": r.elo_tier,
            "totalMatches": r.total_matches or 0,
            "wins": r.wins or 0,
            "totalEarnings": float(r.total_earnings or 0),
            "rank": i + 1,
        }
        for i, r in enumerate(sorted_rows[:50])
    ]


@router.get("/leaderboard/states")
async def get_state_leaderboard(
    game: Optional[str] = Query(None),
    type: str = Query("wins"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from sqlalchemy import case, text

    user_conditions = [
        User.role == "player",
        User.state.isnot(None),
    ]

    if type == "trust":
        result = await db.execute(
            select(
                User.state,
                func.count().label("player_count"),
                func.avg(User.trust_score).cast(text("int")).label("avg_trust"),
                func.array_agg(User.name).label("names"),
                func.array_agg(User.avatar).label("avatars"),
            )
            .where(and_(*user_conditions))
            .group_by(User.state)
            .order_by(func.avg(User.trust_score).desc())
            .limit(36)
        )
        rows = result.fetchall()
        return [
            {
                "state": r.state,
                "playerCount": r.player_count,
                "avgTrust": r.avg_trust,
                "topPlayer": r.names[0] if r.names else None,
                "topAvatar": r.avatars[0] if r.avatars else None,
                "rank": i + 1,
                "score": r.avg_trust,
            }
            for i, r in enumerate(rows)
        ]

    match_conditions = []
    if game and game != "all":
        match_conditions.append(Match.game == game)

    match_ids = None
    if match_conditions:
        match_result = await db.execute(select(Match.id).where(and_(*match_conditions)))
        match_ids = [row[0] for row in match_result.fetchall()]
        if not match_ids:
            return []

    participation_condition = (
        and_(MatchParticipant.user_id == User.id, MatchParticipant.match_id.in_(match_ids))
        if match_ids is not None
        else MatchParticipant.user_id == User.id
    )

    result = await db.execute(
        select(
            User.state,
            func.count(User.id.distinct()).label("player_count"),
            func.count(case((MatchParticipant.rank == 1, 1))).label("total_wins"),
            func.count(MatchParticipant.id).label("total_matches"),
            func.coalesce(func.sum(MatchParticipant.reward.cast(text("numeric"))), 0).label("total_earnings"),
        )
        .select_from(User)
        .outerjoin(MatchParticipant, participation_condition)
        .where(and_(*user_conditions))
        .group_by(User.state)
        .limit(36)
    )
    rows = result.fetchall()

    if type == "earnings":
        sorted_rows = sorted(rows, key=lambda r: float(r.total_earnings or 0), reverse=True)
    elif type == "matches":
        sorted_rows = sorted(rows, key=lambda r: r.total_matches or 0, reverse=True)
    else:
        sorted_rows = sorted(rows, key=lambda r: r.total_wins or 0, reverse=True)

    return [
        {
            "state": r.state,
            "playerCount": r.player_count,
            "totalWins": r.total_wins,
            "totalMatches": r.total_matches,
            "totalEarnings": float(r.total_earnings or 0),
            "rank": i + 1,
            "score": (
                float(r.total_earnings or 0) if type == "earnings"
                else (r.total_matches if type == "matches" else r.total_wins)
            ),
        }
        for i, r in enumerate(sorted_rows[:36])
    ]
