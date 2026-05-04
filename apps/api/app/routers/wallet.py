import re
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text, and_
from app.database import get_db
from app.models.user import User
from app.models.wallet import AddBalanceRequest, WithdrawalRequest, HostEarning
from app.models.match import Match, MatchEscrowTransaction
from app.core.auth import get_current_user

router = APIRouter()

SILVER_TO_GOLD_RATE = 100
GOLD_PER_CONVERSION = 1
MIN_ADD_BALANCE_AMOUNT = 10


@router.get("/wallet")
async def get_wallet(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    add_history = await db.execute(
        select(AddBalanceRequest).where(AddBalanceRequest.user_id == user.id)
    )
    add_reqs = add_history.scalars().all()

    withdraw_history = await db.execute(
        select(WithdrawalRequest).where(WithdrawalRequest.user_id == user.id)
    )
    withdraw_reqs = withdraw_history.scalars().all()

    escrow_txs_result = await db.execute(
        select(MatchEscrowTransaction).where(
            and_(
                MatchEscrowTransaction.user_id == user.id,
                MatchEscrowTransaction.type.in_(["entry_fee", "prize_payout"]),
            )
        )
    )
    escrow_txs = escrow_txs_result.scalars().all()

    match_ids = list({t.match_id for t in escrow_txs})
    match_code_map: dict[int, str] = {}
    if match_ids:
        matches_result = await db.execute(
            select(Match.id, Match.code).where(Match.id.in_(match_ids))
        )
        for row in matches_result.fetchall():
            match_code_map[row[0]] = row[1]

    won_history = [
        {
            "id": t.id,
            "amount": float(t.amount),
            "matchCode": match_code_map.get(t.match_id, str(t.match_id)),
            "createdAt": t.created_at.isoformat() if t.created_at else None,
        }
        for t in escrow_txs if t.type == "prize_payout"
    ]

    spent_history = [
        {
            "id": t.id,
            "amount": float(t.amount),
            "matchCode": match_code_map.get(t.match_id, str(t.match_id)),
            "createdAt": t.created_at.isoformat() if t.created_at else None,
        }
        for t in escrow_txs if t.type == "entry_fee"
    ]

    earnings_history = []
    if user.role in ("host", "admin"):
        earnings_result = await db.execute(
            select(HostEarning).where(HostEarning.host_id == user.id)
        )
        earnings = earnings_result.scalars().all()
        earnings_history = [
            {
                "id": e.id,
                "matchCode": e.match_code,
                "amount": float(e.amount),
                "createdAt": e.created_at.isoformat() if e.created_at else None,
            }
            for e in earnings
        ]

    from app.config import settings

    return {
        "balance": float(user.balance or 0),
        "silverCoins": user.silver_coins or 0,
        "upiId": settings.ADMIN_UPI_ID or "",
        "role": user.role,
        "addBalanceHistory": [
            {
                "id": r.id,
                "amount": float(r.amount),
                "status": r.status,
                "createdAt": r.created_at.isoformat() if r.created_at else None,
                "note": r.utr_number,
            }
            for r in add_reqs
        ],
        "withdrawalHistory": [
            {
                "id": r.id,
                "amount": float(r.amount),
                "status": r.status,
                "createdAt": r.created_at.isoformat() if r.created_at else None,
                "note": r.upi_id,
            }
            for r in withdraw_reqs
        ],
        "wonHistory": won_history,
        "spentHistory": spent_history,
        "earningsHistory": earnings_history,
    }


@router.post("/wallet/add-balance")
async def add_balance(
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    utr_raw = str(body.get("utrNumber") or "").strip().replace(" ", "").upper()
    receipt_url = str(body.get("receiptUrl") or "").strip()
    amount = body.get("amount")

    if not utr_raw or not amount:
        raise HTTPException(400, detail={"error": "UTR and amount required"})
    if not re.match(r"^[A-Z0-9\-]{6,30}$", utr_raw):
        raise HTTPException(400, detail={"error": "Please enter a valid UTR/reference number"})
    if not receipt_url:
        raise HTTPException(400, detail={"error": "Payment receipt is required"})

    numeric_amount = float(str(amount))
    if numeric_amount < MIN_ADD_BALANCE_AMOUNT:
        raise HTTPException(400, detail={"error": f"Minimum add amount is {MIN_ADD_BALANCE_AMOUNT} Gold Coins"})

    existing = await db.execute(
        select(AddBalanceRequest).where(AddBalanceRequest.utr_number == utr_raw)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(409, detail={"error": "This UTR/reference number has already been submitted"})

    req = AddBalanceRequest(
        user_id=user.id,
        utr_number=utr_raw,
        amount=str(numeric_amount),
        receipt_url=receipt_url,
        status="pending",
    )
    db.add(req)
    try:
        await db.commit()
    except Exception as e:
        if "23505" in str(e):
            raise HTTPException(409, detail={"error": "This UTR/reference number has already been submitted"})
        raise

    return {"success": True, "message": "Request submitted successfully"}


@router.post("/wallet/withdraw")
async def withdraw(
    body: dict,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    amount = body.get("amount")
    upi_id = body.get("upiId") or body.get("upi_id")
    if not amount or not upi_id:
        raise HTTPException(400, detail={"error": "Amount and UPI ID required"})

    numeric_amount = float(str(amount))
    if numeric_amount <= 0:
        raise HTTPException(400, detail={"error": "Invalid amount"})
    if numeric_amount < 10:
        raise HTTPException(400, detail={"error": "Minimum withdrawal amount is 10 Gold Coins"})

    result = await db.execute(
        text("UPDATE users SET balance = balance - :amount WHERE id = :uid AND balance >= :amount RETURNING balance"),
        {"amount": numeric_amount, "uid": user.id},
    )
    row = result.fetchone()
    if not row:
        raise HTTPException(400, detail={"error": "Insufficient balance"})

    req = WithdrawalRequest(user_id=user.id, amount=str(numeric_amount), upi_id=upi_id, status="pending")
    db.add(req)
    await db.commit()
    return {"success": True, "message": "Withdrawal requested"}


@router.post("/wallet/convert-silver")
async def convert_silver(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    current_silver = user.silver_coins or 0
    if current_silver < SILVER_TO_GOLD_RATE:
        raise HTTPException(400, detail={"error": f"You need at least {SILVER_TO_GOLD_RATE} Silver Coins to convert. You have {current_silver}."})

    batches = current_silver // SILVER_TO_GOLD_RATE
    silver_to_spend = batches * SILVER_TO_GOLD_RATE
    gold_to_earn = batches * GOLD_PER_CONVERSION

    result = await db.execute(
        text("UPDATE users SET silver_coins = silver_coins - :silver, balance = balance + :gold WHERE id = :uid AND silver_coins >= :silver RETURNING id"),
        {"silver": silver_to_spend, "gold": gold_to_earn, "uid": user.id},
    )
    if not result.fetchone():
        raise HTTPException(400, detail={"error": "Insufficient Silver Coins. Please try again."})

    await db.commit()
    return {"success": True, "message": f"Converted {silver_to_spend} Silver Coins into {gold_to_earn} Gold Coins!"}
