# Workspace

## Overview

pnpm workspace monorepo. The API backend has been migrated from TypeScript (Express.js) to Python (FastAPI). The frontend remains TypeScript/React.

## Stack

### API Backend (`apps/api/`)
- **Language**: Python 3.11
- **Framework**: FastAPI + python-socketio (ASGI)
- **Database**: PostgreSQL via SQLAlchemy (async) + asyncpg driver
- **Auth**: python-jose JWT (30d expiry, `{"userId": int, "role": str}` payload)
- **Migrations**: Alembic
- **Server**: Uvicorn (port 8080)
- **Entry point**: `app.main:application` (socketio ASGI wrapper around FastAPI)
- **WebSocket**: Socket.IO at `/api/socket.io/`

### Frontend (`artifacts/tournax/`)
- **Framework**: React + Vite
- **Language**: TypeScript

### Shared Infrastructure
- **Monorepo tool**: pnpm workspaces
- **Node.js version**: 24
- **Package manager**: pnpm

## Key Routes (all prefixed `/api`)
- `GET /healthz` — health check (public)
- `POST /auth/*` — register, login, OTP flow, Google OAuth
- `GET /games` — public game list
- `GET /matches` — list matches (auth required)
- `POST /matches` — create match (host/admin)
- `GET /leaderboard` — leaderboard (auth required)
- `GET /store/items` — store items (auth required)
- All other routes mirror the original TypeScript API exactly

## Error Format
All errors return `{"error": "..."}` (not FastAPI default `{"detail": "..."}`).

## Python Key Commands
- Start server: `cd apps/api && uvicorn app.main:application --host 0.0.0.0 --port 8080 --reload`
- Run migrations: `cd apps/api && alembic upgrade head`
- Generate migration: `cd apps/api && alembic revision --autogenerate -m "description"`

## TypeScript Key Commands
- `pnpm run typecheck` — full typecheck across all packages
- `pnpm --filter @workspace/api-spec run codegen` — regenerate API hooks from OpenAPI spec

## Architecture Notes
- `apps/api/app/models/` — SQLAlchemy ORM models (snake_case columns → camelCase JSON)
- `apps/api/app/routers/` — FastAPI router modules (one per domain)
- `apps/api/app/services/` — elo_service, notify_service, email_service, storage_service, scheduler
- `apps/api/app/core/` — auth (JWT), security (bcrypt), middleware (request logging)
- `apps/api/app/websocket/manager.py` — Socket.IO server instance
- OTP store: in-memory dict, key `"register:{email}"` or `"reset:{email}"`, max 3 attempts, 10min expiry
- Login bonus: +10 silver on first login each day
- Trust tiers: <300=Risky, <500=Beginner, <700=Trusted, <900=Veteran, >=900=Elite
