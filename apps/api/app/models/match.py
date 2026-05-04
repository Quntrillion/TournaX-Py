from sqlalchemy import Column, Integer, String, Boolean, Numeric, DateTime, Text
from datetime import datetime, timezone
from app.models import Base


def _now():
    return datetime.now(timezone.utc)


class Match(Base):
    __tablename__ = "matches"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String, nullable=False, unique=True)
    game = Column(String, nullable=False)
    mode = Column(String, nullable=False)
    team_size = Column("team_size", Integer, nullable=False, default=1)
    entry_fee = Column("entry_fee", Numeric(10, 2), nullable=False)
    showcase_prize_pool = Column("showcase_prize_pool", Numeric(10, 2), nullable=False, default=0)
    start_time = Column("start_time", DateTime(timezone=True), nullable=False)
    status = Column(String, nullable=False, default="upcoming")
    slots = Column(Integer, nullable=False)
    filled_slots = Column("filled_slots", Integer, nullable=False, default=0)
    host_id = Column("host_id", Integer, nullable=False)
    room_id = Column("room_id", String)
    room_password = Column("room_password", String)
    room_released = Column("room_released", Boolean, nullable=False, default=False)
    description = Column(Text)
    thumbnail_image = Column("thumbnail_image", String)
    host_contribution = Column("host_contribution", Numeric(10, 2), nullable=False, default=0)
    escrow_balance = Column("escrow_balance", Numeric(10, 2), nullable=False, default=0)
    host_stake = Column("host_stake", Numeric(10, 2), nullable=False, default=0)
    host_commission_percent = Column("host_commission_percent", Numeric(5, 2), nullable=False, default=10)
    escrow_status = Column("escrow_status", String, nullable=False, default="pending")
    prize_distributed_at = Column("prize_distributed_at", DateTime(timezone=True))
    min_trust_score = Column("min_trust_score", Integer, nullable=False, default=0)
    category = Column(String)
    map = Column(String)
    result_screenshot_url = Column("result_screenshot_url", String)
    result_screenshot_urls = Column("result_screenshot_urls", Text)
    screenshot_uploaded_at = Column("screenshot_uploaded_at", DateTime(timezone=True))
    result_skip_reason = Column("result_skip_reason", String)
    reward_distribution = Column("reward_distribution", Text)
    is_esports_only = Column("is_esports_only", Boolean, nullable=False, default=False)
    stream_link = Column("stream_link", String)
    custom_rules = Column("custom_rules", Text)
    group_id = Column("group_id", Integer)
    reminder_sent_at = Column("reminder_sent_at", DateTime(timezone=True))
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class MatchEscrowTransaction(Base):
    __tablename__ = "match_escrow_transactions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    match_id = Column("match_id", Integer, nullable=False)
    user_id = Column("user_id", Integer)
    type = Column(String, nullable=False)
    amount = Column(Numeric(10, 2), nullable=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class MatchParticipant(Base):
    __tablename__ = "match_participants"

    id = Column(Integer, primary_key=True, autoincrement=True)
    match_id = Column("match_id", Integer, nullable=False)
    user_id = Column("user_id", Integer, nullable=False)
    team_name = Column("team_name", String)
    team_number = Column("team_number", Integer, nullable=False)
    rank = Column(Integer)
    kills = Column(Integer)
    reward = Column(Numeric(10, 2))
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class MatchPlayer(Base):
    __tablename__ = "match_players"

    id = Column(Integer, primary_key=True, autoincrement=True)
    participant_id = Column("participant_id", Integer, nullable=False)
    match_id = Column("match_id", Integer, nullable=False)
    ign = Column(String, nullable=False)
    uid = Column(String, nullable=False)
    position = Column(Integer, nullable=False, default=1)


class TournamentBracket(Base):
    __tablename__ = "tournament_brackets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    match_id = Column("match_id", Integer, nullable=False, unique=True)
    bracket_data = Column("bracket_data", Text, nullable=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)
    updated_at = Column("updated_at", DateTime(timezone=True), default=_now)
