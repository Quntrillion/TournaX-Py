# Tournax — Backend Migration Prompt (TypeScript → Python FastAPI + Folder Restructure)

> Yeh prompt ek AI coding agent ko dena hai (jaise Replit Agent, Cursor, ya Claude Code).
> Isse seedha paste karo aur agent poora kaam kar dega.

---

## CONTEXT & GOAL

Tournax ek gaming tournament platform hai. Abhi ka codebase ek pnpm monorepo hai jisme:
- **Frontend**: `artifacts/tournax/` — React + Vite + Tailwind (isse TOUCH NAHI KARNA)
- **Backend**: `artifacts/api-server/` — Express.js (TypeScript) — **ISKO PYTHON FASTAPI MEIN MIGRATE KARNA HAI**
- **Shared libs**: `lib/db/` (Drizzle ORM), `lib/api-zod/`, `lib/api-client-react/`, `lib/api-spec/`

**Task**: Poora backend TypeScript se Python FastAPI mein shift karo aur folder structure ko properly reorganize karo. Frontend ka code bilkul nahi badlega.

---

## STEP 1 — NEW FOLDER STRUCTURE

Current messy structure se yeh clean structure banana hai:

```
tournax/                          ← root (repo)
├── apps/
│   ├── web/                      ← (rename from artifacts/tournax/) React frontend — UNCHANGED
│   └── api/                      ← NEW Python FastAPI backend
│       ├── app/
│       │   ├── __init__.py
│       │   ├── main.py           ← FastAPI app entry point
│       │   ├── config.py         ← env vars / settings
│       │   ├── database.py       ← SQLAlchemy async engine + session
│       │   ├── models/           ← SQLAlchemy ORM models (one file per domain)
│       │   │   ├── __init__.py
│       │   │   ├── user.py
│       │   │   ├── match.py
│       │   │   ├── wallet.py
│       │   │   ├── group.py
│       │   │   ├── auction.py
│       │   │   ├── social.py
│       │   │   ├── store.py
│       │   │   └── notification.py
│       │   ├── schemas/          ← Pydantic request/response models
│       │   │   ├── __init__.py
│       │   │   ├── user.py
│       │   │   ├── match.py
│       │   │   ├── wallet.py
│       │   │   ├── auth.py
│       │   │   └── ...
│       │   ├── routers/          ← FastAPI routers (one per domain)
│       │   │   ├── __init__.py
│       │   │   ├── auth.py
│       │   │   ├── matches.py
│       │   │   ├── users.py
│       │   │   ├── wallet.py
│       │   │   ├── admin.py
│       │   │   ├── games.py
│       │   │   ├── groups.py
│       │   │   ├── leaderboard.py
│       │   │   ├── auctions.py
│       │   │   ├── store.py
│       │   │   ├── posts.py
│       │   │   ├── referral.py
│       │   │   ├── push.py
│       │   │   ├── storage.py
│       │   │   ├── ai.py
│       │   │   └── health.py
│       │   ├── services/         ← Business logic layer
│       │   │   ├── __init__.py
│       │   │   ├── auth_service.py
│       │   │   ├── match_service.py
│       │   │   ├── wallet_service.py
│       │   │   ├── notify_service.py
│       │   │   ├── elo_service.py
│       │   │   └── storage_service.py
│       │   ├── core/             ← Auth, security, middleware
│       │   │   ├── __init__.py
│       │   │   ├── auth.py       ← JWT verify / deps
│       │   │   ├── security.py   ← password hash, token generation
│       │   │   └── middleware.py ← rate limiting, logging
│       │   └── websocket/        ← Socket.IO / WebSocket handlers
│       │       ├── __init__.py
│       │       └── manager.py
│       ├── migrations/           ← Alembic migrations
│       │   └── env.py
│       ├── requirements.txt
│       ├── pyproject.toml
│       ├── alembic.ini
│       └── Dockerfile
├── packages/                     ← Shared code (replaces lib/)
│   ├── api-spec/                 ← OpenAPI spec — UNCHANGED
│   └── api-client/               ← Generated React Query client — UNCHANGED
├── scripts/                      ← Dev scripts — UNCHANGED
├── docs/
│   └── MIGRATION.md
├── docker-compose.yml            ← NEW: dev environment
├── package.json                  ← root (only frontend workspace now)
├── pnpm-workspace.yaml           ← Updated
└── README.md
```

---

## STEP 2 — PYTHON DEPENDENCIES

`apps/api/requirements.txt`:
```
fastapi>=0.115.0
uvicorn[standard]>=0.30.0
sqlalchemy[asyncio]>=2.0.0
asyncpg>=0.30.0
alembic>=1.14.0
pydantic>=2.10.0
pydantic-settings>=2.0.0
python-jose[cryptography]>=3.3.0
passlib[bcrypt]>=1.7.4
python-multipart>=0.0.12
aiofiles>=24.0.0
httpx>=0.28.0
redis>=5.0.0
socketio>=5.11.0
python-socketio>=5.11.0
pywebpush>=2.0.0
google-generativeai>=0.8.0
boto3>=1.35.0          # S3-compatible object storage
pillow>=11.0.0
slowapi>=0.1.9         # Rate limiting
loguru>=0.7.0
```

`apps/api/pyproject.toml`:
```toml
[project]
name = "tournax-api"
version = "0.1.0"
requires-python = ">=3.12"

[tool.ruff]
line-length = 100

[tool.mypy]
strict = true
```

---

## STEP 3 — DATABASE MODELS (SQLAlchemy)

Convert karo `lib/db/src/schema/` ke saare Drizzle tables ko SQLAlchemy async models mein.

### `apps/api/app/models/user.py`
```python
from sqlalchemy import (
    Column, Integer, String, Boolean, Numeric, DateTime, Text, Enum as PGEnum
)
from sqlalchemy.orm import DeclarativeBase
from datetime import datetime
import enum

class Base(DeclarativeBase):
    pass

class UserRole(str, enum.Enum):
    player = "player"
    host = "host"
    admin = "admin"

class UserStatus(str, enum.Enum):
    pending = "pending"
    active = "active"
    banned = "banned"

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String, nullable=False, unique=True)
    password = Column(String)
    google_id = Column(String, unique=True)
    name = Column(String)
    handle = Column(String, unique=True)
    avatar = Column(String, default="🔥")
    game = Column(String)
    game_uid = Column(String)
    role = Column(PGEnum(UserRole), nullable=False, default=UserRole.player)
    balance = Column(Numeric(10, 2), nullable=False, default=0)
    silver_coins = Column(Integer, nullable=False, default=0)
    last_login_date = Column(String)
    login_streak = Column(Integer, nullable=False, default=0)
    max_streak = Column(Integer, nullable=False, default=0)
    paid_matches_played = Column(Integer, nullable=False, default=0)
    status = Column(PGEnum(UserStatus), nullable=False, default=UserStatus.pending)
    profile_setup = Column(Boolean, nullable=False, default=False)
    recommended = Column(Boolean, nullable=False, default=False)
    followers_count = Column(Integer, nullable=False, default=0)
    following_count = Column(Integer, nullable=False, default=0)
    instagram = Column(String)
    discord = Column(String)
    x = Column(String)
    youtube = Column(String)
    twitch = Column(String)
    referral_code = Column(String, unique=True)
    referral_bonus_until = Column(String)
    trust_score = Column(Integer, nullable=False, default=500)
    trust_tier = Column(String, nullable=False, default="Trusted")
    host_rating_avg = Column(Numeric(3, 2), nullable=False, default=0)
    host_rating_count = Column(Integer, nullable=False, default=0)
    host_badge = Column(String, nullable=False, default="New Host")
    elo = Column(Integer, nullable=False, default=1000)
    elo_tier = Column(String, nullable=False, default="Bronze")
    bio = Column(Text)
    state = Column(String)
    city = Column(String)
    equipped_frame = Column(String)
    equipped_badge = Column(String)
    equipped_handle_color = Column(String)
    is_esports_player = Column(Boolean, nullable=False, default=False)
    game_ign = Column(String)
    is_game_verified = Column(Boolean, nullable=False, default=False)
    verification_code = Column(String)
    is_lft = Column(Boolean, nullable=False, default=False)
    lft_role = Column(String)
    early_bird = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
```

Isi tarah saare dusre models bhi banana hai: `Match`, `MatchParticipant`, `WalletTransaction`, `Group`, `GroupMessage`, `Auction`, `Notification`, `PushSubscription`, `Post`, `Follow`, `HostReview`, `HostRating`, `Referral`, `TrustScoreEvent`, `Game`, `StoreItem`, `UserInventory`, etc.

---

## STEP 4 — FASTAPI APP ENTRY POINT

### `apps/api/app/main.py`
```python
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import socketio

from app.database import init_db
from app.core.middleware import setup_rate_limits
from app.websocket.manager import sio
from app.routers import (
    health, auth, matches, users, wallet, admin,
    games, groups, leaderboard, auctions, store,
    posts, referral, push, storage, ai
)

@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield

app = FastAPI(
    title="TournaX API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount Socket.IO
socket_app = socketio.ASGIApp(sio, other_asgi_app=app)

# Register all routers
app.include_router(health.router, prefix="/api")
app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(matches.router, prefix="/api/matches", tags=["matches"])
app.include_router(users.router, prefix="/api/users", tags=["users"])
app.include_router(wallet.router, prefix="/api/wallet", tags=["wallet"])
app.include_router(admin.router, prefix="/api/admin", tags=["admin"])
app.include_router(games.router, prefix="/api/games", tags=["games"])
app.include_router(groups.router, prefix="/api/groups", tags=["groups"])
app.include_router(leaderboard.router, prefix="/api/leaderboard", tags=["leaderboard"])
app.include_router(auctions.router, prefix="/api/auctions", tags=["auctions"])
app.include_router(store.router, prefix="/api/store", tags=["store"])
app.include_router(posts.router, prefix="/api/posts", tags=["posts"])
app.include_router(referral.router, prefix="/api/referral", tags=["referral"])
app.include_router(push.router, prefix="/api/push", tags=["push"])
app.include_router(storage.router, prefix="/api/storage", tags=["storage"])
app.include_router(ai.router, prefix="/api/ai", tags=["ai"])
```

### `apps/api/app/database.py`
```python
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from app.config import settings

engine = create_async_engine(
    settings.DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://"),
    echo=False,
    pool_size=10,
    max_overflow=20,
)

AsyncSessionLocal = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)

async def get_db() -> AsyncSession:
    async with AsyncSessionLocal() as session:
        yield session

async def init_db():
    from app.models import Base
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
```

### `apps/api/app/config.py`
```python
from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    DATABASE_URL: str
    JWT_SECRET: str
    JWT_EXPIRES_IN: str = "7d"
    PORT: int = 8000
    VAPID_PUBLIC_KEY: str = ""
    VAPID_PRIVATE_KEY: str = ""
    VAPID_EMAIL: str = "mailto:admin@tournax.app"
    GEMINI_API_KEY: str = ""
    S3_BUCKET: str = ""
    S3_ACCESS_KEY: str = ""
    S3_SECRET_KEY: str = ""
    S3_ENDPOINT: str = ""
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASS: str = ""
    REDIS_URL: str = "redis://localhost:6379"

    class Config:
        env_file = ".env"

settings = Settings()
```

---

## STEP 5 — AUTH ROUTER (Full example to follow for all routers)

### `apps/api/app/core/auth.py`
```python
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.database import get_db
from app.models.user import User
from app.config import settings

bearer_scheme = HTTPBearer()

def create_token(user_id: int, role: str) -> str:
    payload = {"userId": user_id, "role": role}
    return jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")

def verify_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")

async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    payload = verify_token(credentials.credentials)
    result = await db.execute(select(User).where(User.id == payload["userId"]))
    user = result.scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user

async def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="Admin only")
    return user

async def require_host(user: User = Depends(get_current_user)) -> User:
    if user.role not in ("host", "admin"):
        raise HTTPException(status_code=403, detail="Host only")
    return user
```

### `apps/api/app/routers/auth.py`
```python
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from passlib.context import CryptContext
from app.database import get_db
from app.models.user import User
from app.schemas.auth import LoginRequest, RegisterRequest, AuthResponse
from app.core.auth import create_token, get_current_user
from app.core.security import hash_password, verify_password
import random, string

router = APIRouter()
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def generate_referral_code() -> str:
    return "TX" + "".join(random.choices(string.ascii_uppercase + string.digits, k=6))

@router.post("/login", response_model=AuthResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).where(User.email == body.email))
    user = result.scalar_one_or_none()
    if not user or not verify_password(body.password, user.password):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if user.status == "banned":
        raise HTTPException(status_code=403, detail="Account banned")
    token = create_token(user.id, user.role)
    return {"token": token, "user": user}

@router.post("/register", response_model=AuthResponse)
async def register(body: RegisterRequest, db: AsyncSession = Depends(get_db)):
    existing = await db.execute(select(User).where(User.email == body.email))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Email already registered")
    user = User(
        email=body.email,
        password=hash_password(body.password),
        referral_code=generate_referral_code(),
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    token = create_token(user.id, user.role)
    return {"token": token, "user": user}

@router.get("/me")
async def get_me(user: User = Depends(get_current_user)):
    return user
```

---

## STEP 6 — MATCHES ROUTER (Full conversion from TypeScript)

Convert `artifacts/api-server/src/routes/matches.ts` COMPLETELY to `apps/api/app/routers/matches.py`.

Key functions to port:
- `generateCode()` → Python equivalent with `TX` prefix
- `getTrustTier(score)` → pure function
- `getHostBadge(matches_hosted, avg_rating)` → pure function
- `addTrustScoreEvent(db, user_id, event_type, point_change, reason, match_id)` → async service function
- `recomputeHostRating(db, host_id)` → async service function
- `serializeMatch(match, user_id)` → async function returning full match dict

All endpoints to convert:
- `GET /matches` — list with filters (status, game, fee range, search)
- `POST /matches` — create match (host only)
- `GET /matches/:id` — get single match
- `PUT /matches/:id` — update match (host only)
- `POST /matches/:id/join` — join match
- `POST /matches/:id/leave` — leave match
- `POST /matches/:id/release-room` — release room credentials
- `POST /matches/:id/submit-result` — submit result with screenshot
- `POST /matches/:id/distribute-prize` — admin distribute prizes
- `POST /matches/:id/complaint` — file complaint
- `GET /matches/:id/participants` — list participants
- `POST /matches/:id/squad` — add squad member
- `POST /matches/:id/review` — review host
- `GET /my-matches` — user's joined matches

Use SQLAlchemy async queries replacing all Drizzle ORM queries. Maintain EXACT same business logic (ELO calculation, trust score events, escrow balance, prize distribution).

---

## STEP 7 — SERVICES LAYER

Extract shared business logic into `apps/api/app/services/`:

### `apps/api/app/services/elo_service.py`
Port from `artifacts/api-server/src/lib/elo.ts`:
```python
def calc_elo_change(winner_elo: int, loser_elo: int, k: int = 32) -> tuple[int, int]:
    expected_winner = 1 / (1 + 10 ** ((loser_elo - winner_elo) / 400))
    expected_loser = 1 - expected_winner
    winner_change = round(k * (1 - expected_winner))
    loser_change = round(k * (0 - expected_loser))
    return winner_change, loser_change

def get_tier_from_elo(elo: int) -> str:
    if elo < 1000: return "Bronze"
    if elo < 1200: return "Silver"
    if elo < 1500: return "Gold"
    if elo < 1800: return "Platinum"
    if elo < 2100: return "Diamond"
    return "Master"
```

### `apps/api/app/services/notify_service.py`
Port from `artifacts/api-server/src/lib/notify.ts`:
```python
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.models.notification import Notification, PushSubscription
from app.websocket.manager import sio

async def notify(db: AsyncSession, user_id: int, type: str, message: str, url: str = "/notifications"):
    notif = Notification(user_id=user_id, type=type, message=message)
    db.add(notif)
    await db.commit()
    await db.refresh(notif)

    # Emit via Socket.IO
    await sio.emit("notification:new", {
        "id": notif.id,
        "type": type,
        "message": message,
        "url": url,
        "read": False,
        "createdAt": notif.created_at.isoformat(),
    }, room=f"user-{user_id}")

    # Web push
    result = await db.execute(
        select(PushSubscription).where(PushSubscription.user_id == user_id)
    )
    subs = result.scalars().all()
    # Send webpush to each subscription...
```

### `apps/api/app/services/storage_service.py`
Port from `artifacts/api-server/src/lib/objectStorage.ts`:
- S3-compatible upload using `boto3`
- ACL management (public/private)
- Presigned URLs

---

## STEP 8 — WEBSOCKET (Socket.IO)

### `apps/api/app/websocket/manager.py`
```python
import socketio
from app.core.auth import verify_token

sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins="*",
    socketio_path="/api/socket.io",
)

@sio.event
async def connect(sid, environ, auth):
    token = (auth or {}).get("token")
    if not token:
        raise socketio.exceptions.ConnectionRefusedError("Unauthorized")
    try:
        payload = verify_token(token)
    except Exception:
        raise socketio.exceptions.ConnectionRefusedError("Invalid token")
    user_id = payload["userId"]
    await sio.save_session(sid, {"user_id": user_id})
    await sio.enter_room(sid, f"user-{user_id}")

@sio.event
async def disconnect(sid):
    pass

@sio.on("join:group")
async def join_group(sid, data):
    session = await sio.get_session(sid)
    user_id = session["user_id"]
    group_id = data.get("groupId")
    # verify membership, then:
    await sio.enter_room(sid, f"group-{group_id}")

@sio.on("group:message")
async def group_message(sid, data):
    # handle group chat messages
    pass
```

---

## STEP 9 — REMAINING ROUTERS TO PORT

Port ALL of these from TypeScript to Python, maintaining exact same API contract (same URLs, same request/response shapes):

| TypeScript file | Python file |
|---|---|
| `routes/admin.ts` | `routers/admin.py` |
| `routes/wallet.ts` | `routers/wallet.py` |
| `routes/users.ts` | `routers/users.py` |
| `routes/games.ts` | `routers/games.py` |
| `routes/groups.ts` | `routers/groups.py` |
| `routes/leaderboard.ts` | `routers/leaderboard.py` |
| `routes/auctions.ts` | `routers/auctions.py` |
| `routes/store.ts` | `routers/store.py` |
| `routes/posts.ts` | `routers/posts.py` |
| `routes/referral.ts` | `routers/referral.py` |
| `routes/push.ts` | `routers/push.py` |
| `routes/storage.ts` | `routers/storage.py` |
| `routes/ai.ts` | `routers/ai.py` (Gemini AI integration) |
| `routes/health.ts` | `routers/health.py` |

**IMPORTANT**: Every route must maintain EXACT same HTTP method + path. Frontend ka koi bhi code change nahi hoga.

---

## STEP 10 — BACKGROUND TASKS (replacing setInterval from index.ts)

Port the two background jobs from `artifacts/api-server/src/index.ts`:

### `apps/api/app/services/scheduler.py`
```python
import asyncio
from loguru import logger
from app.database import AsyncSessionLocal

async def send_match_reminders():
    """Runs every 5 minutes — sends notifications for matches starting in ~15-30 min"""
    from sqlalchemy import select, and_, is_
    from app.models.match import Match, MatchParticipant
    from app.services.notify_service import notify
    from datetime import datetime, timedelta

    async with AsyncSessionLocal() as db:
        now = datetime.utcnow()
        window_start = now + timedelta(minutes=14)
        window_end = now + timedelta(minutes=31)
        # ... port exact logic from TypeScript

async def cleanup_old_messages():
    """Runs every 6 hours — deletes expired group messages"""
    # ... port exact logic from TypeScript

async def start_scheduler():
    while True:
        await send_match_reminders()
        await asyncio.sleep(5 * 60)

async def start_cleanup_scheduler():
    while True:
        await cleanup_old_messages()
        await asyncio.sleep(6 * 60 * 60)
```

In `main.py` lifespan mein add karo:
```python
import asyncio
from app.services.scheduler import start_scheduler, start_cleanup_scheduler

@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    asyncio.create_task(start_scheduler())
    asyncio.create_task(start_cleanup_scheduler())
    yield
```

---

## STEP 11 — ALEMBIC SETUP

```bash
cd apps/api
alembic init migrations
```

`alembic.ini` mein set karo:
```
sqlalchemy.url = postgresql+asyncpg://...
```

`migrations/env.py`:
```python
from app.models import Base
target_metadata = Base.metadata
```

---

## STEP 12 — DOCKER & DEV SETUP

### `apps/api/Dockerfile`
```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
CMD ["uvicorn", "app.main:socket_app", "--host", "0.0.0.0", "--port", "8000", "--factory"]
```

### Root `docker-compose.yml`
```yaml
version: "3.9"
services:
  api:
    build: ./apps/api
    ports:
      - "8000:8000"
    environment:
      - DATABASE_URL=${DATABASE_URL}
      - JWT_SECRET=${JWT_SECRET}
    depends_on:
      - db
      - redis

  web:
    build: ./apps/web
    ports:
      - "5173:5173"

  db:
    image: postgres:16
    environment:
      POSTGRES_DB: tournax
      POSTGRES_USER: tournax
      POSTGRES_PASSWORD: password
    ports:
      - "5432:5432"

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"
```

---

## STEP 13 — UPDATE WORKSPACE CONFIG

### Updated `pnpm-workspace.yaml`
```yaml
packages:
  - apps/web
  - packages/*
  - scripts

# Remove apps/api (Python project, not Node)
```

### Updated root `package.json`
```json
{
  "name": "tournax",
  "private": true,
  "scripts": {
    "dev:web": "pnpm --filter web dev",
    "build:web": "pnpm --filter web build",
    "dev:api": "cd apps/api && uvicorn app.main:socket_app --reload --port 8000",
    "typecheck": "pnpm -r --filter './apps/web' --filter './packages/**' run typecheck"
  }
}
```

---

## STEP 14 — WHAT TO DELETE AFTER MIGRATION

Once Python backend is verified working:
- `artifacts/api-server/` — OLD TypeScript backend (delete)
- `artifacts/mockup-sandbox/` — delete
- `lib/` — move `api-spec` and `api-client-react` to `packages/`, delete rest
- `attached_assets/` — move to `docs/assets/` or delete
- Root `tsconfig.json`, `tsconfig.base.json` — update to only cover frontend

---

## CRITICAL REQUIREMENTS

1. **API contract must be IDENTICAL** — same URLs, same JSON request/response structure. Frontend (`apps/web`) ka ek bhi line change nahi hoga.
2. **Authentication** — JWT tokens ka same structure maintain karo (`{ userId, role }`).
3. **WebSocket events** — same event names: `notification:new`, `join:group`, `group:message`, `match:update` etc.
4. **Database schema** — same PostgreSQL tables, same column names (Python models mein `snake_case` use karo jo already snake_case hai DB mein).
5. **Decimal precision** — wallet balances `Numeric(10,2)` maintain karo, kabhi `float` use mat karo.
6. **Transactions** — wallet operations atomic transactions mein honi chahiye (SQLAlchemy `async with db.begin()`).
7. **Error responses** — `{ "detail": "message" }` format (FastAPI default), jo frontend ke `{ "error": "message" }` se alag hai — frontend ke `api-client-react` mein error handling check karo aur accordingly adjust karo.
8. **Rate limiting** — `slowapi` use karo: `/api/auth/login` (50/15min), `/api/auth/send-register-otp` (15/15min), global (1000/15min).

---

## VERIFICATION CHECKLIST

Migration complete hone ke baad verify karo:

- [ ] `uvicorn app.main:socket_app --reload` successfully starts
- [ ] `GET /api/health` returns `{ "status": "ok" }`
- [ ] `POST /api/auth/login` returns JWT token
- [ ] `GET /api/matches` returns match list
- [ ] WebSocket connection works from frontend
- [ ] Wallet transactions are atomic
- [ ] Admin routes require admin role
- [ ] All Pydantic schemas validate correctly
- [ ] Alembic migrations generate clean SQL
- [ ] Docker compose brings up entire stack

---

*Generated for Tournax codebase — github.com/Quntrillion/Tournax*
