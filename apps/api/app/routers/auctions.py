from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, delete, text
from app.database import get_db
from app.models.user import User
from app.models.auction import Auction, AuctionTeam, AuctionPlayer, AuctionBid, AuctionResult
from app.core.auth import get_current_user

router = APIRouter()


def _require_host_or_admin(user: User):
    if user.role not in ("admin", "host"):
        raise HTTPException(403, detail={"error": "Admin only"})


def _require_player(user: User):
    if user.role != "player":
        raise HTTPException(403, detail={"error": "Only players can bid"})


@router.get("/auctions")
async def list_auctions(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Auction).order_by(Auction.created_at))
    auctions = result.scalars().all()
    output = []
    for a in auctions:
        teams_result = await db.execute(select(AuctionTeam).where(AuctionTeam.auction_id == a.id))
        teams = teams_result.scalars().all()
        bids_result = await db.execute(select(AuctionBid).where(AuctionBid.auction_id == a.id))
        bids = bids_result.scalars().all()
        total_pool = sum(float(b.amount) for b in bids)
        output.append({
            "id": a.id, "title": a.title, "tournamentName": a.tournament_name,
            "hostId": a.host_id, "bannerUrl": a.banner_url, "status": a.status,
            "startTime": a.start_time.isoformat() if a.start_time else None,
            "endTime": a.end_time.isoformat() if a.end_time else None,
            "createdAt": a.created_at.isoformat() if a.created_at else None,
            "teamsCount": len(teams), "totalPool": total_pool,
        })
    return output


@router.get("/auctions/my-history")
async def my_auction_history(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    bids_result = await db.execute(
        select(AuctionBid.auction_id).where(AuctionBid.user_id == user.id)
    )
    auction_ids = list({row[0] for row in bids_result.fetchall()})
    if not auction_ids:
        return []

    result = await db.execute(
        select(Auction).where(
            and_(Auction.id.in_(auction_ids), Auction.status == "completed")
        ).order_by(Auction.created_at)
    )
    auctions = result.scalars().all()

    output = []
    for a in auctions:
        teams_result = await db.execute(select(AuctionTeam).where(AuctionTeam.auction_id == a.id))
        all_bids_result = await db.execute(select(AuctionBid).where(AuctionBid.auction_id == a.id))
        all_bids = all_bids_result.scalars().all()
        my_bids = [b for b in all_bids if b.user_id == user.id]
        total_pool = sum(float(b.amount) for b in all_bids)
        my_total_bid = sum(float(b.amount) for b in my_bids)
        result_row = await db.execute(
            select(AuctionResult).where(AuctionResult.auction_id == a.id)
        )
        auction_result = result_row.scalar_one_or_none()
        output.append({
            "id": a.id, "title": a.title, "tournamentName": a.tournament_name,
            "status": a.status, "teamsCount": len(teams_result.scalars().all()),
            "totalPool": total_pool, "myTotalBid": my_total_bid,
            "result": {
                "firstTeamId": auction_result.first_team_id,
                "secondTeamId": auction_result.second_team_id,
                "thirdTeamId": auction_result.third_team_id,
            } if auction_result else None,
        })
    return output


@router.get("/auctions/{auction_id}")
async def get_auction(
    auction_id: int,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(Auction).where(Auction.id == auction_id))
    auction = result.scalar_one_or_none()
    if not auction:
        raise HTTPException(404, detail={"error": "Auction not found"})

    teams_result = await db.execute(
        select(AuctionTeam).where(AuctionTeam.auction_id == auction_id).order_by(AuctionTeam.display_order)
    )
    teams = teams_result.scalars().all()

    players_result = await db.execute(
        select(AuctionPlayer).where(AuctionPlayer.auction_id == auction_id).order_by(AuctionPlayer.position)
    )
    players = players_result.scalars().all()

    bids_result = await db.execute(select(AuctionBid).where(AuctionBid.auction_id == auction_id))
    bids = bids_result.scalars().all()

    team_bid_totals: dict[int, float] = {}
    user_bids: dict[int, float] = {}
    total_pool = 0.0
    for bid in bids:
        amt = float(bid.amount)
        team_bid_totals[bid.team_id] = team_bid_totals.get(bid.team_id, 0) + amt
        total_pool += amt
        if bid.user_id == user.id:
            user_bids[bid.team_id] = user_bids.get(bid.team_id, 0) + amt

    teams_with_details = [
        {
            "id": t.id, "auctionId": t.auction_id, "name": t.name, "logo": t.logo,
            "displayOrder": t.display_order,
            "players": [
                {"id": p.id, "name": p.name, "avatar": p.avatar, "position": p.position}
                for p in players if p.team_id == t.id
            ],
            "totalBidAmount": team_bid_totals.get(t.id, 0),
            "myBidAmount": user_bids.get(t.id, 0),
        }
        for t in teams
    ]

    auction_result = None
    if auction.status == "completed":
        res = await db.execute(select(AuctionResult).where(AuctionResult.auction_id == auction_id))
        r = res.scalar_one_or_none()
        if r:
            auction_result = {"firstTeamId": r.first_team_id, "secondTeamId": r.second_team_id, "thirdTeamId": r.third_team_id, "totalPool": str(r.total_pool), "platformFee": str(r.platform_fee)}

    return {
        "id": auction.id, "title": auction.title, "tournamentName": auction.tournament_name,
        "hostId": auction.host_id, "bannerUrl": auction.banner_url, "status": auction.status,
        "startTime": auction.start_time.isoformat() if auction.start_time else None,
        "endTime": auction.end_time.isoformat() if auction.end_time else None,
        "createdAt": auction.created_at.isoformat() if auction.created_at else None,
        "teams": teams_with_details, "totalPool": total_pool, "result": auction_result,
    }


@router.post("/auctions")
async def create_auction(
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_host_or_admin(user)
    title = body.get("title")
    tournament_name = body.get("tournamentName")
    if not title or not tournament_name:
        raise HTTPException(400, detail={"error": "title and tournamentName are required"})

    from datetime import datetime
    start_time = datetime.fromisoformat(body["startTime"]) if body.get("startTime") else None
    end_time = datetime.fromisoformat(body["endTime"]) if body.get("endTime") else None

    auction = Auction(
        title=title, tournament_name=tournament_name, host_id=user.id,
        banner_url=body.get("bannerUrl"), start_time=start_time, end_time=end_time,
    )
    db.add(auction)
    await db.commit()
    await db.refresh(auction)
    return {"id": auction.id, "title": auction.title, "tournamentName": auction.tournament_name, "status": auction.status}


@router.put("/auctions/{auction_id}")
async def update_auction(
    auction_id: int,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_host_or_admin(user)
    result = await db.execute(select(Auction).where(Auction.id == auction_id))
    auction = result.scalar_one_or_none()
    if not auction:
        raise HTTPException(404, detail={"error": "Auction not found"})
    if user.role == "host" and auction.host_id != user.id:
        raise HTTPException(403, detail={"error": "You can only edit your own auctions"})
    if auction.status in ("completed", "cancelled"):
        raise HTTPException(400, detail={"error": "Cannot edit a finished auction"})

    from datetime import datetime
    if body.get("title"):
        auction.title = body["title"]
    if body.get("tournamentName"):
        auction.tournament_name = body["tournamentName"]
    if "startTime" in body:
        auction.start_time = datetime.fromisoformat(body["startTime"]) if body["startTime"] else None
    if "endTime" in body:
        auction.end_time = datetime.fromisoformat(body["endTime"]) if body["endTime"] else None

    await db.commit()
    await db.refresh(auction)
    return {"id": auction.id, "title": auction.title, "status": auction.status}


@router.post("/auctions/{auction_id}/go-live")
async def go_live(auction_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _require_host_or_admin(user)
    result = await db.execute(select(Auction).where(Auction.id == auction_id))
    auction = result.scalar_one_or_none()
    if not auction:
        raise HTTPException(404, detail={"error": "Auction not found"})
    if user.role == "host" and auction.host_id != user.id:
        raise HTTPException(403, detail={"error": "You can only manage your own auctions"})
    if auction.status != "upcoming":
        raise HTTPException(400, detail={"error": "Auction is not in upcoming status"})
    auction.status = "live"
    await db.commit()
    return {"success": True}


@router.post("/auctions/{auction_id}/stop")
async def stop_auction(auction_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _require_host_or_admin(user)
    result = await db.execute(select(Auction).where(Auction.id == auction_id))
    auction = result.scalar_one_or_none()
    if not auction:
        raise HTTPException(404, detail={"error": "Auction not found"})
    if user.role == "host" and auction.host_id != user.id:
        raise HTTPException(403, detail={"error": "You can only manage your own auctions"})
    if auction.status != "live":
        raise HTTPException(400, detail={"error": "Auction is not live"})
    auction.status = "upcoming"
    await db.commit()
    return {"success": True}


@router.post("/auctions/{auction_id}/cancel")
async def cancel_auction(auction_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _require_host_or_admin(user)
    result = await db.execute(select(Auction).where(Auction.id == auction_id))
    auction = result.scalar_one_or_none()
    if not auction:
        raise HTTPException(404, detail={"error": "Auction not found"})
    if user.role == "host" and auction.host_id != user.id:
        raise HTTPException(403, detail={"error": "You can only cancel your own auctions"})
    if auction.status in ("completed", "cancelled"):
        raise HTTPException(400, detail={"error": "Auction is already finished"})

    bids_result = await db.execute(select(AuctionBid).where(AuctionBid.auction_id == auction_id))
    bids = bids_result.scalars().all()
    for bid in bids:
        await db.execute(
            text("UPDATE users SET balance = balance + :amt WHERE id = :uid"),
            {"amt": float(bid.amount), "uid": bid.user_id},
        )
    auction.status = "cancelled"
    await db.commit()
    return {"success": True, "message": "Auction cancelled and all bids refunded"}


@router.post("/auctions/{auction_id}/submit-result")
async def submit_result(
    auction_id: int,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_host_or_admin(user)
    result = await db.execute(select(Auction).where(Auction.id == auction_id))
    auction = result.scalar_one_or_none()
    if not auction:
        raise HTTPException(404, detail={"error": "Auction not found"})
    if user.role == "host" and auction.host_id != user.id:
        raise HTTPException(403, detail={"error": "You can only submit results for your own auctions"})
    if auction.status == "completed":
        raise HTTPException(400, detail={"error": "Result already submitted"})
    if auction.status == "cancelled":
        raise HTTPException(400, detail={"error": "Auction is cancelled"})

    first_team_id = int(body.get("firstTeamId") or 0)
    second_team_id = int(body.get("secondTeamId") or 0)
    third_team_id = int(body.get("thirdTeamId") or 0)
    if not first_team_id or not second_team_id or not third_team_id:
        raise HTTPException(400, detail={"error": "firstTeamId, secondTeamId, thirdTeamId required"})
    if len({first_team_id, second_team_id, third_team_id}) != 3:
        raise HTTPException(400, detail={"error": "Each placement must be a different team"})

    bids_result = await db.execute(select(AuctionBid).where(AuctionBid.auction_id == auction_id))
    bids = bids_result.scalars().all()
    total_pool = sum(float(b.amount) for b in bids)
    platform_fee = round(total_pool * 0.12, 2)
    remaining_pool = round(total_pool - platform_fee, 2)
    host_commission = round(platform_fee * 0.5, 2)
    platform_share = round(platform_fee - host_commission, 2)

    team_totals: dict[int, float] = {}
    team_bidders: dict[int, list[dict]] = {}
    for bid in bids:
        amt = float(bid.amount)
        team_totals[bid.team_id] = team_totals.get(bid.team_id, 0) + amt
        if bid.team_id not in team_bidders:
            team_bidders[bid.team_id] = []
        existing = next((b for b in team_bidders[bid.team_id] if b["userId"] == bid.user_id), None)
        if existing:
            existing["amount"] += amt
        else:
            team_bidders[bid.team_id].append({"userId": bid.user_id, "amount": amt})

    team_rewards = {
        first_team_id: round(remaining_pool * 0.50, 2),
        second_team_id: round(remaining_pool * 0.30, 2),
        third_team_id: round(remaining_pool * 0.20, 2),
    }

    existing_result = await db.execute(select(AuctionResult).where(AuctionResult.auction_id == auction_id))
    if existing_result.scalar_one_or_none():
        raise HTTPException(400, detail={"error": "Result already submitted"})

    for team_id, team_reward in team_rewards.items():
        team_total = team_totals.get(team_id, 0)
        bidders = team_bidders.get(team_id, [])
        if team_total == 0 or not bidders:
            continue
        non_host_bidders = [b for b in bidders if b["userId"] != auction.host_id]
        if not non_host_bidders:
            continue
        distributed = 0.0
        for i, bidder in enumerate(non_host_bidders):
            is_last = (i == len(non_host_bidders) - 1)
            user_reward = (round(team_reward - distributed, 2) if is_last
                           else round((bidder["amount"] / team_total) * team_reward, 2))
            distributed += user_reward
            if user_reward > 0:
                await db.execute(
                    text("UPDATE users SET balance = balance + :amt WHERE id = :uid"),
                    {"amt": user_reward, "uid": bidder["userId"]},
                )

    await db.execute(
        text("UPDATE users SET balance = balance + :amt WHERE id = :uid"),
        {"amt": host_commission, "uid": auction.host_id},
    )

    db.add(AuctionResult(
        auction_id=auction_id,
        first_team_id=first_team_id,
        second_team_id=second_team_id,
        third_team_id=third_team_id,
        total_pool=str(total_pool),
        platform_fee=str(platform_fee),
    ))
    auction.status = "completed"
    await db.commit()

    return {"success": True, "message": "Result submitted and rewards distributed!", "platformShare": platform_share, "hostCommission": host_commission}


@router.post("/auctions/{auction_id}/teams")
async def add_team(auction_id: int, body: dict, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _require_host_or_admin(user)
    result = await db.execute(select(Auction).where(Auction.id == auction_id))
    auction = result.scalar_one_or_none()
    if not auction:
        raise HTTPException(404, detail={"error": "Auction not found"})
    if user.role == "host" and auction.host_id != user.id:
        raise HTTPException(403, detail={"error": "You can only manage your own auctions"})
    name = body.get("name")
    if not name:
        raise HTTPException(400, detail={"error": "name is required"})
    team = AuctionTeam(auction_id=auction_id, name=name, logo=body.get("logo"), display_order=body.get("displayOrder", 0))
    db.add(team)
    await db.commit()
    await db.refresh(team)
    return {"id": team.id, "name": team.name, "logo": team.logo, "displayOrder": team.display_order}


@router.put("/auctions/{auction_id}/teams/{team_id}")
async def update_team(auction_id: int, team_id: int, body: dict, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _require_host_or_admin(user)
    result = await db.execute(select(AuctionTeam).where(AuctionTeam.id == team_id))
    team = result.scalar_one_or_none()
    if not team:
        raise HTTPException(404, detail={"error": "Team not found"})
    if body.get("name"):
        team.name = body["name"]
    if "logo" in body:
        team.logo = body["logo"]
    if "displayOrder" in body:
        team.display_order = body["displayOrder"]
    await db.commit()
    await db.refresh(team)
    return {"id": team.id, "name": team.name, "logo": team.logo, "displayOrder": team.display_order}


@router.delete("/auctions/{auction_id}/teams/{team_id}")
async def delete_team(auction_id: int, team_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _require_host_or_admin(user)
    await db.execute(delete(AuctionPlayer).where(AuctionPlayer.team_id == team_id))
    await db.execute(delete(AuctionTeam).where(AuctionTeam.id == team_id))
    await db.commit()
    return {"success": True}


@router.post("/auctions/{auction_id}/teams/{team_id}/players")
async def add_player(auction_id: int, team_id: int, body: dict, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _require_host_or_admin(user)
    name = body.get("name")
    if not name:
        raise HTTPException(400, detail={"error": "name is required"})
    player = AuctionPlayer(auction_id=auction_id, team_id=team_id, name=name, avatar=body.get("avatar"), position=body.get("position", 1))
    db.add(player)
    await db.commit()
    await db.refresh(player)
    return {"id": player.id, "name": player.name, "avatar": player.avatar, "position": player.position}


@router.put("/auctions/{auction_id}/teams/{team_id}/players/{player_id}")
async def update_player(auction_id: int, team_id: int, player_id: int, body: dict, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _require_host_or_admin(user)
    result = await db.execute(select(AuctionPlayer).where(AuctionPlayer.id == player_id))
    player = result.scalar_one_or_none()
    if not player:
        raise HTTPException(404, detail={"error": "Player not found"})
    if body.get("name"):
        player.name = body["name"]
    if "avatar" in body:
        player.avatar = body["avatar"]
    if "position" in body:
        player.position = body["position"]
    await db.commit()
    await db.refresh(player)
    return {"id": player.id, "name": player.name, "avatar": player.avatar, "position": player.position}


@router.delete("/auctions/{auction_id}/teams/{team_id}/players/{player_id}")
async def delete_player(auction_id: int, team_id: int, player_id: int, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    _require_host_or_admin(user)
    await db.execute(delete(AuctionPlayer).where(AuctionPlayer.id == player_id))
    await db.commit()
    return {"success": True}


@router.post("/auctions/{auction_id}/bid")
async def place_bid(
    auction_id: int,
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    _require_player(user)
    result = await db.execute(select(Auction).where(Auction.id == auction_id))
    auction = result.scalar_one_or_none()
    if not auction:
        raise HTTPException(404, detail={"error": "Auction not found"})
    if auction.status != "live":
        raise HTTPException(400, detail={"error": "Auction is not live. Bidding is closed."})

    team_id = body.get("teamId")
    amount = body.get("amount")
    parsed_amount = float(str(amount or 0))
    if not team_id or parsed_amount < 1:
        raise HTTPException(400, detail={"error": "teamId and a minimum bid of 1 GC are required"})

    team_result = await db.execute(
        select(AuctionTeam).where(and_(AuctionTeam.id == int(team_id), AuctionTeam.auction_id == auction_id))
    )
    if not team_result.scalar_one_or_none():
        raise HTTPException(404, detail={"error": "Team not found in this auction"})

    deduct_result = await db.execute(
        text("UPDATE users SET balance = balance - :amt WHERE id = :uid AND balance >= :amt RETURNING balance"),
        {"amt": parsed_amount, "uid": user.id},
    )
    if not deduct_result.fetchone():
        raise HTTPException(400, detail={"error": "Insufficient balance"})

    db.add(AuctionBid(auction_id=auction_id, team_id=int(team_id), user_id=user.id, amount=str(parsed_amount)))
    await db.commit()
    return {"success": True, "message": "Bid placed successfully!"}
