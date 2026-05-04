from sqlalchemy import Column, Integer, String, Boolean, Numeric, DateTime, Text
from datetime import datetime, timezone
from app.models import Base


def _now():
    return datetime.now(timezone.utc)


class Auction(Base):
    __tablename__ = "auctions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    title = Column(String, nullable=False)
    tournament_name = Column("tournament_name", String, nullable=False)
    host_id = Column("host_id", Integer, nullable=False)
    banner_url = Column("banner_url", String)
    status = Column(String, nullable=False, default="upcoming")
    start_time = Column("start_time", DateTime(timezone=True))
    end_time = Column("end_time", DateTime(timezone=True))
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class AuctionTeam(Base):
    __tablename__ = "auction_teams"

    id = Column(Integer, primary_key=True, autoincrement=True)
    auction_id = Column("auction_id", Integer, nullable=False)
    name = Column(String, nullable=False)
    logo = Column(String)
    display_order = Column("display_order", Integer, default=0)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class AuctionPlayer(Base):
    __tablename__ = "auction_players"

    id = Column(Integer, primary_key=True, autoincrement=True)
    auction_id = Column("auction_id", Integer, nullable=False)
    team_id = Column("team_id", Integer, nullable=False)
    name = Column(String, nullable=False)
    avatar = Column(String)
    position = Column(Integer, default=1)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class AuctionBid(Base):
    __tablename__ = "auction_bids"

    id = Column(Integer, primary_key=True, autoincrement=True)
    auction_id = Column("auction_id", Integer, nullable=False)
    team_id = Column("team_id", Integer, nullable=False)
    user_id = Column("user_id", Integer, nullable=False)
    amount = Column(Numeric(10, 2), nullable=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class AuctionResult(Base):
    __tablename__ = "auction_results"

    id = Column(Integer, primary_key=True, autoincrement=True)
    auction_id = Column("auction_id", Integer, nullable=False, unique=True)
    first_team_id = Column("first_team_id", Integer, nullable=False)
    second_team_id = Column("second_team_id", Integer, nullable=False)
    third_team_id = Column("third_team_id", Integer, nullable=False)
    total_pool = Column("total_pool", Numeric(10, 2))
    platform_fee = Column("platform_fee", Numeric(10, 2))
    created_at = Column("created_at", DateTime(timezone=True), default=_now)
