from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text
from datetime import datetime, timezone
from app.models import Base


def _now():
    return datetime.now(timezone.utc)


class Group(Base):
    __tablename__ = "groups"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String, nullable=False)
    avatar = Column(String, default="🎮")
    type = Column(String, nullable=False, default="host")
    created_by = Column("created_by", Integer, nullable=False)
    max_members = Column("max_members", Integer)
    message_retention_days = Column("message_retention_days", Integer, nullable=False, default=3)
    is_public = Column("is_public", Boolean, nullable=False, default=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class GroupMember(Base):
    __tablename__ = "group_members"

    id = Column(Integer, primary_key=True, autoincrement=True)
    group_id = Column("group_id", Integer, nullable=False)
    user_id = Column("user_id", Integer, nullable=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class GroupMessage(Base):
    __tablename__ = "group_messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    group_id = Column("group_id", Integer, nullable=False)
    from_user_id = Column("from_user_id", Integer, nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class GroupJoinRequest(Base):
    __tablename__ = "group_join_requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    group_id = Column("group_id", Integer, nullable=False)
    user_id = Column("user_id", Integer, nullable=False)
    status = Column(String, nullable=False, default="pending")
    created_at = Column("created_at", DateTime(timezone=True), default=_now)
