import struct
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional
from app.database import get_db
from app.models.user import User
from app.core.auth import get_current_user
from app.services.storage_service import upload_file, get_presigned_upload_url, download_object

router = APIRouter()

UPLOAD_PROFILES = {
    "receipt": {"maxBytes": 5 * 1024 * 1024, "mimeTypes": ["image/jpeg", "image/png", "image/webp", "application/pdf"]},
    "matchResult": {"maxBytes": 6 * 1024 * 1024, "mimeTypes": ["image/jpeg", "image/png", "image/webp"]},
    "gameVerification": {"maxBytes": 4 * 1024 * 1024, "mimeTypes": ["image/jpeg", "image/png", "image/webp"]},
    "avatar": {"maxBytes": 2 * 1024 * 1024, "mimeTypes": ["image/jpeg", "image/png", "image/webp"]},
    "general": {"maxBytes": 5 * 1024 * 1024, "mimeTypes": ["image/jpeg", "image/png", "image/webp"]},
}


def _detect_mime(data: bytes) -> Optional[str]:
    if len(data) >= 3 and data[0] == 0xFF and data[1] == 0xD8 and data[2] == 0xFF:
        return "image/jpeg"
    if len(data) >= 8 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if len(data) >= 4 and data[:4] == b"%PDF":
        return "application/pdf"
    return None


def _has_suspicious_payload(data: bytes, mime_type: str) -> bool:
    sample = data[:min(len(data), 256 * 1024)].decode("latin-1", errors="replace").lower()
    if any(x in sample for x in ["<script", "<svg", "<?php", "<html"]):
        return True
    if mime_type == "application/pdf":
        return any(x in sample for x in ["/javascript", "/js", "/openaction", "/launch", "/aa"])
    return False


@router.post("/storage/uploads/request-url")
async def request_upload_url(
    request: Request,
    user: User = Depends(get_current_user),
):
    if user.role not in ("host", "admin", "player"):
        raise HTTPException(403, detail={"error": "Unauthorized"})

    body = await request.json()
    name = body.get("name")
    size = body.get("size")
    content_type = (body.get("contentType") or "").lower()

    if not name or size is None or not content_type:
        raise HTTPException(400, detail={"error": "Missing or invalid required fields"})

    profile = UPLOAD_PROFILES["avatar"]
    if size > profile["maxBytes"] or content_type not in profile["mimeTypes"]:
        raise HTTPException(415, detail={"error": "Unsupported or oversized file"})

    try:
        upload_url, object_path = await get_presigned_upload_url(content_type, user.id)
        return {"uploadURL": upload_url, "objectPath": object_path, "metadata": {"name": name, "size": size, "contentType": content_type}}
    except Exception:
        raise HTTPException(500, detail={"error": "Failed to generate upload URL"})


@router.post("/storage/uploads/file")
async def upload_file_endpoint(
    file: UploadFile = File(...),
    context: Optional[str] = Form(None),
    user: User = Depends(get_current_user),
):
    if user.role not in ("host", "admin", "player"):
        raise HTTPException(403, detail={"error": "Unauthorized"})

    if not file:
        raise HTTPException(400, detail={"error": "No file provided"})

    upload_context = context if context in UPLOAD_PROFILES else "general"
    profile = UPLOAD_PROFILES[upload_context]
    data = await file.read()

    if not data:
        raise HTTPException(400, detail={"error": "File is empty"})

    if len(data) > profile["maxBytes"]:
        max_mb = profile["maxBytes"] // 1024 // 1024
        raise HTTPException(413, detail={"error": f"File is too large. Maximum size is {max_mb}MB."})

    claimed_mime = (file.content_type or "").lower()
    if claimed_mime not in profile["mimeTypes"]:
        raise HTTPException(415, detail={"error": "Unsupported file type"})

    detected_mime = _detect_mime(data)
    if not detected_mime or detected_mime != claimed_mime:
        raise HTTPException(415, detail={"error": "File content does not match the selected file type"})

    if _has_suspicious_payload(data, detected_mime):
        raise HTTPException(400, detail={"error": "File failed safety checks"})

    try:
        object_path = await upload_file(data, detected_mime, user.id, file.filename or "", upload_context)
        return {"objectPath": object_path}
    except Exception:
        raise HTTPException(500, detail={"error": "Failed to upload file"})


@router.get("/storage/public-objects/{file_path:path}")
async def serve_public_object(file_path: str):
    try:
        data = await download_object(f"public/{file_path}")
        return StreamingResponse(iter([data]), media_type="application/octet-stream")
    except Exception:
        raise HTTPException(404, detail={"error": "File not found"})


@router.get("/storage/objects/{path:path}")
async def serve_object(
    path: str,
    user: User = Depends(get_current_user),
):
    try:
        data = await download_object(path)
        return StreamingResponse(iter([data]), media_type="application/octet-stream")
    except Exception as e:
        raise HTTPException(404, detail={"error": "Object not found"})
