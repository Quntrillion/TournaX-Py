from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text
from sqlalchemy.dialects.postgresql import JSONB
from datetime import datetime, timezone
from app.models import Base


def _now():
    return datetime.now(timezone.utc)


class Post(Base):
    __tablename__ = "posts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column("user_id", Integer, nullable=False)
    image_url = Column("image_url", String, nullable=False)
    media_type = Column("media_type", String, nullable=False, default="image")
    caption = Column(Text)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class PostLike(Base):
    __tablename__ = "post_likes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    post_id = Column("post_id", Integer, nullable=False)
    user_id = Column("user_id", Integer, nullable=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class PostComment(Base):
    __tablename__ = "post_comments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    post_id = Column("post_id", Integer, nullable=False)
    user_id = Column("user_id", Integer, nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class PostMention(Base):
    __tablename__ = "post_mentions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    post_id = Column("post_id", Integer, nullable=False)
    mentioned_user_id = Column("mentioned_user_id", Integer, nullable=False)


class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, autoincrement=True)
    from_user_id = Column("from_user_id", Integer, nullable=False)
    to_user_id = Column("to_user_id", Integer, nullable=False)
    content = Column(Text, nullable=False)
    read = Column(Boolean, nullable=False, default=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class MessageReaction(Base):
    __tablename__ = "message_reactions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    message_id = Column("message_id", Integer, nullable=False)
    user_id = Column("user_id", Integer, nullable=False)
    emoji = Column(String, nullable=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class MessageRequest(Base):
    __tablename__ = "message_requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    from_user_id = Column("from_user_id", Integer, nullable=False)
    to_user_id = Column("to_user_id", Integer, nullable=False)
    status = Column(String, nullable=False, default="pending")
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column("user_id", Integer, nullable=False)
    type = Column(String, nullable=False)
    message = Column(Text, nullable=False)
    read = Column(Boolean, nullable=False, default=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column("user_id", Integer, nullable=False)
    endpoint = Column(String, nullable=False, unique=True)
    subscription = Column(JSONB, nullable=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)
