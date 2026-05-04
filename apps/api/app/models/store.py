from sqlalchemy import Column, Integer, String, DateTime
from datetime import datetime, timezone
from app.models import Base


def _now():
    return datetime.now(timezone.utc)


class Game(Base):
    __tablename__ = "games"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String, nullable=False, unique=True)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class GameMode(Base):
    __tablename__ = "game_modes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    game_id = Column("game_id", Integer, nullable=False)
    name = Column(String, nullable=False)
    team_size = Column("team_size", Integer, nullable=False, default=1)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)
