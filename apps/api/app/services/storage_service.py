import boto3
import uuid
import mimetypes
from botocore.config import Config
from app.config import settings
import logging
logger = logging.getLogger(__name__)


def _get_s3_client():
    return boto3.client(
        "s3",
        endpoint_url=settings.S3_ENDPOINT or "http://127.0.0.1:1106",
        aws_access_key_id=settings.S3_ACCESS_KEY or "placeholder",
        aws_secret_access_key=settings.S3_SECRET_KEY or "placeholder",
        config=Config(signature_version="s3v4"),
        region_name="auto",
    )


async def upload_file(data: bytes, content_type: str, owner_id: int, original_name: str = "", context: str = "general") -> str:
    try:
        client = _get_s3_client()
        bucket = settings.S3_BUCKET or "tournax"
        ext = mimetypes.guess_extension(content_type) or ""
        if ext == ".jpe":
            ext = ".jpg"
        key = f"uploads/{context}/{owner_id}/{uuid.uuid4().hex}{ext}"
        client.put_object(
            Bucket=bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return f"/api/storage/objects/{key}"
    except Exception as e:
        logger.error(f"Storage upload failed: {e}")
        raise


async def get_presigned_upload_url(content_type: str, owner_id: int) -> tuple[str, str]:
    try:
        client = _get_s3_client()
        bucket = settings.S3_BUCKET or "tournax"
        ext = mimetypes.guess_extension(content_type) or ""
        if ext == ".jpe":
            ext = ".jpg"
        key = f"uploads/avatars/{owner_id}/{uuid.uuid4().hex}{ext}"
        url = client.generate_presigned_url(
            "put_object",
            Params={"Bucket": bucket, "Key": key, "ContentType": content_type},
            ExpiresIn=300,
        )
        return url, f"/api/storage/objects/{key}"
    except Exception as e:
        logger.error(f"Presigned URL generation failed: {e}")
        raise


async def download_object(key: str) -> bytes:
    try:
        client = _get_s3_client()
        bucket = settings.S3_BUCKET or "tournax"
        response = client.get_object(Bucket=bucket, Key=key)
        return response["Body"].read()
    except Exception as e:
        logger.error(f"Storage download failed: {e}")
        raise
