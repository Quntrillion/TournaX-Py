import socketio
from app.config import settings

sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins="*",
    socketio_path="socket.io",
)


@sio.event
async def connect(sid, environ, auth):
    from app.core.auth import verify_token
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
    user_id = session.get("user_id")
    group_id = data.get("groupId")
    if user_id and group_id:
        await sio.enter_room(sid, f"group-{group_id}")


@sio.on("join:match")
async def join_match(sid, data):
    session = await sio.get_session(sid)
    user_id = session.get("user_id")
    match_id = data.get("matchId")
    if user_id and match_id:
        await sio.enter_room(sid, f"match-{match_id}")


@sio.on("group:message")
async def group_message(sid, data):
    pass
