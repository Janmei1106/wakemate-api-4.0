"""Verify LINE webhook signatures and handle follow state without chat replies."""
import base64
import hashlib
import hmac
import json
import os
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy.orm import Session
from fastapi import Depends

from app.database import get_db
from app.line_models import LineBinding

router = APIRouter(tags=["LINE"])


def signature_matches(body: bytes, signature: str, secret: str) -> bool:
    if not body or not signature or not secret:
        return False
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).digest()
    expected = base64.b64encode(digest).decode("utf-8")
    if len(expected) != len(signature):
        return False
    return hmac.compare_digest(expected, signature)


@router.post("/line/webhook")
async def line_webhook(request: Request, db: Session = Depends(get_db)):
    secret = os.getenv("LINE_CHANNEL_SECRET", "").strip()
    body = await request.body()
    signature = request.headers.get("x-line-signature", "")
    if not signature_matches(body, signature, secret):
        raise HTTPException(400, "invalid_line_signature")
    try:
        payload = json.loads(body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(400, "invalid_line_signature")

    events = payload.get("events") if isinstance(payload, dict) else None
    if not isinstance(events, list):
        return {"status": "ok"}

    now = datetime.now(timezone.utc)
    for event in events:
        if not isinstance(event, dict):
            continue
        source = event.get("source") if isinstance(event.get("source"), dict) else {}
        line_user_id = source.get("userId")
        if not isinstance(line_user_id, str) or not line_user_id:
            continue
        binding = db.query(LineBinding).filter(LineBinding.line_user_id == line_user_id).first()
        if binding is None:
            continue
        if event.get("type") == "unfollow":
            binding.enabled = False
            binding.updated_at = now
        elif event.get("type") == "follow":
            # A manual disable stays off after the user adds the official account again.
            if not binding.disabled_by_user:
                binding.enabled = True
            binding.updated_at = now
    db.commit()
    return {"status": "ok"}
