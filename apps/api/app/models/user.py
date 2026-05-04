from sqlalchemy import Column, Integer, String, Boolean, Numeric, DateTime, Text
from sqlalchemy.dialects.postgresql import JSONB
from datetime import datetime, timezone
from app.models import Base


def _now():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String, nullable=False, unique=True)
    password = Column(String)
    google_id = Column("google_id", String, unique=True)
    name = Column(String)
    handle = Column(String, unique=True)
    avatar = Column(String, default="🔥")
    game = Column(String)
    game_uid = Column("game_uid", String)
    role = Column(String, nullable=False, default="player")
    balance = Column(Numeric(10, 2), nullable=False, default=0)
    silver_coins = Column("silver_coins", Integer, nullable=False, default=0)
    last_login_date = Column("last_login_date", String)
    login_streak = Column("login_streak", Integer, nullable=False, default=0)
    max_streak = Column("max_streak", Integer, nullable=False, default=0)
    paid_matches_played = Column("paid_matches_played", Integer, nullable=False, default=0)
    status = Column(String, nullable=False, default="pending")
    profile_setup = Column("profile_setup", Boolean, nullable=False, default=False)
    recommended = Column(Boolean, nullable=False, default=False)
    followers_count = Column("followers_count", Integer, nullable=False, default=0)
    following_count = Column("following_count", Integer, nullable=False, default=0)
    instagram = Column(String)
    discord = Column(String)
    x = Column(String)
    youtube = Column(String)
    twitch = Column(String)
    referral_code = Column("referral_code", String, unique=True)
    referral_bonus_until = Column("referral_bonus_until", String)
    daily_task_date = Column("daily_task_date", String)
    daily_wins = Column("daily_wins", Integer, nullable=False, default=0)
    daily_paid_matches = Column("daily_paid_matches", Integer, nullable=False, default=0)
    tournament_wins = Column("tournament_wins", Integer, nullable=False, default=0)
    daily_tournament_wins = Column("daily_tournament_wins", Integer, nullable=False, default=0)
    daily_invite_shared = Column("daily_invite_shared", Integer, nullable=False, default=0)
    equipped_frame = Column("equipped_frame", String)
    equipped_badge = Column("equipped_badge", String)
    equipped_handle_color = Column("equipped_handle_color", String)
    is_esports_player = Column("is_esports_player", Boolean, nullable=False, default=False)
    game_ign = Column("game_ign", String)
    is_game_verified = Column("is_game_verified", Boolean, nullable=False, default=False)
    verification_code = Column("verification_code", String)
    trust_score = Column("trust_score", Integer, nullable=False, default=500)
    trust_tier = Column("trust_tier", String, nullable=False, default="Trusted")
    host_rating_avg = Column("host_rating_avg", Numeric(3, 2), nullable=False, default=0)
    host_rating_count = Column("host_rating_count", Integer, nullable=False, default=0)
    host_badge = Column("host_badge", String, nullable=False, default="New Host")
    bio = Column(Text)
    ingame_role = Column("ingame_role", String)
    profile_animation = Column("profile_animation", String)
    profile_color = Column("profile_color", String)
    state = Column(String)
    city = Column(String)
    is_lft = Column("is_lft", Boolean, nullable=False, default=False)
    lft_role = Column("lft_role", String)
    elo = Column(Integer, nullable=False, default=1000)
    elo_tier = Column("elo_tier", String, nullable=False, default="Bronze")
    early_bird = Column("early_bird", Boolean, nullable=False, default=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class TrustScoreEvent(Base):
    __tablename__ = "trust_score_events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column("user_id", Integer, nullable=False)
    event_type = Column("event_type", String, nullable=False)
    point_change = Column("point_change", Integer, nullable=False)
    reason = Column(String, nullable=False)
    match_id = Column("match_id", Integer)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class Referral(Base):
    __tablename__ = "referrals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    referrer_id = Column("referrer_id", Integer, nullable=False)
    referred_id = Column("referred_id", Integer, nullable=False, unique=True)
    completed = Column(Boolean, nullable=False, default=False)
    referrer_rewarded = Column("referrer_rewarded", Boolean, nullable=False, default=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class Follow(Base):
    __tablename__ = "follows"

    id = Column(Integer, primary_key=True, autoincrement=True)
    follower_id = Column("follower_id", Integer, nullable=False)
    following_id = Column("following_id", Integer, nullable=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class SquadMember(Base):
    __tablename__ = "squad_members"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column("user_id", Integer, nullable=False)
    name = Column(String, nullable=False)
    uid = Column(String, nullable=False)
    ign = Column(String)
    game = Column(String)
    linked_user_id = Column("linked_user_id", Integer)
    role = Column(String)
    is_igl = Column("is_igl", Boolean, nullable=False, default=False)
    is_backup = Column("is_backup", Boolean, nullable=False, default=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class EsportsStats(Base):
    __tablename__ = "esports_stats"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column("user_id", Integer, nullable=False)
    game = Column(String, nullable=False)
    stats = Column(JSONB, nullable=False, default={})
    updated_at = Column("updated_at", DateTime(timezone=True), default=_now)


class SquadRequest(Base):
    __tablename__ = "squad_requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    from_user_id = Column("from_user_id", Integer, nullable=False)
    to_user_id = Column("to_user_id", Integer, nullable=False)
    game = Column(String, nullable=False)
    role = Column(String)
    uid = Column(String)
    ign = Column(String)
    is_backup = Column("is_backup", Boolean, nullable=False, default=False)
    status = Column(String, nullable=False, default="pending")
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class Complaint(Base):
    __tablename__ = "complaints"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column("user_id", Integer, nullable=False)
    subject = Column(String, nullable=False)
    description = Column(String, nullable=False)
    host_handle = Column("host_handle", String)
    image_url = Column("image_url", String)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class HostApplication(Base):
    __tablename__ = "host_applications"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column("user_id", Integer, nullable=False)
    handle = Column(String, nullable=False)
    name = Column(String)
    game_ign = Column("game_ign", String)
    phone_number = Column("phone_number", String)
    experience = Column(String, nullable=False)
    previous_hosting = Column("previous_hosting", String)
    proof_images = Column("proof_images", JSONB, nullable=False, default=[])
    status = Column(String, nullable=False, default="pending")
    admin_notes = Column("admin_notes", String)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)
    updated_at = Column("updated_at", DateTime(timezone=True), default=_now)


class UserCosmetic(Base):
    __tablename__ = "user_cosmetics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column("user_id", Integer, nullable=False)
    item_id = Column("item_id", String, nullable=False)
    category = Column(String, nullable=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class HostRating(Base):
    __tablename__ = "host_ratings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    match_id = Column("match_id", Integer, nullable=False)
    rater_id = Column("rater_id", Integer, nullable=False)
    host_id = Column("host_id", Integer, nullable=False)
    prize_on_time = Column("prize_on_time", Boolean, nullable=False, default=True)
    room_code_on_time = Column("room_code_on_time", Boolean, nullable=False, default=True)
    overall_rating = Column("overall_rating", Integer, nullable=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class HostReview(Base):
    __tablename__ = "host_reviews"

    id = Column(Integer, primary_key=True, autoincrement=True)
    match_id = Column("match_id", Integer, nullable=False)
    reviewer_id = Column("reviewer_id", Integer, nullable=False)
    host_id = Column("host_id", Integer, nullable=False)
    rating = Column(Integer, nullable=False)
    comment = Column(Text)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)
