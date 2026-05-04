from sqlalchemy import Column, Integer, String, Numeric, DateTime, Text
from datetime import datetime, timezone
from app.models import Base


def _now():
    return datetime.now(timezone.utc)


class AddBalanceRequest(Base):
    __tablename__ = "add_balance_requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column("user_id", Integer, nullable=False)
    utr_number = Column("utr_number", String, nullable=False, unique=True)
    amount = Column(Numeric(10, 2), nullable=False)
    receipt_url = Column("receipt_url", String)
    status = Column(String, nullable=False, default="pending")
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class WithdrawalRequest(Base):
    __tablename__ = "withdrawal_requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column("user_id", Integer, nullable=False)
    amount = Column(Numeric(10, 2), nullable=False)
    upi_id = Column("upi_id", String, nullable=False)
    status = Column(String, nullable=False, default="pending")
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class HostEarning(Base):
    __tablename__ = "host_earnings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    host_id = Column("host_id", Integer, nullable=False)
    match_id = Column("match_id", Integer, nullable=False)
    match_code = Column("match_code", String, nullable=False)
    amount = Column(Numeric(10, 2), nullable=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)


class PlatformEarning(Base):
    __tablename__ = "platform_earnings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    match_id = Column("match_id", Integer, nullable=False)
    match_code = Column("match_code", String, nullable=False)
    host_id = Column("host_id", Integer, nullable=False)
    amount = Column(Numeric(10, 2), nullable=False)
    created_at = Column("created_at", DateTime(timezone=True), default=_now)
