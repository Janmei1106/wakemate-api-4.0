"""Send due caffeine reminders from the latest stored recommendation rows."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy.exc import IntegrityError

from app import line_client
from app.line_flex import build_caffeine_flex, reminder_key
from app.line_models import LineBinding, LineDelivery, LineQuotaSnapshot
from app.line_recommendations import GRACE, due_recommendations, still_current

# A crashed sender can be retried on a later cron. The LINE retry key stays the same.
STUCK_AFTER = timedelta(minutes=2)


def _now():
    return datetime.now(timezone.utc)


def _aware(value, fallback):
    if value is None:
        return fallback
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _record(db, binding, row, timing, amount, status, detail=None, sent=False, retry_key=None):
    delivery = LineDelivery(
        user_id=binding.user_id,
        reminder_key=reminder_key(timing, amount),
        recommendation_id=getattr(row, "id", None),
        run_id=getattr(row, "run_id", None),
        recommended_timing=timing,
        recommended_amount=amount,
        status=status,
        detail=detail,
        retry_key=retry_key,
        sent_at=_now() if sent else None,
    )
    db.add(delivery)
    try:
        db.commit()
        return delivery
    except IntegrityError:
        db.rollback()
        return None


def _can_attempt(existing, now):
    if existing.status == "failed":
        return True
    if existing.status != "sending":
        return False
    return now - _aware(existing.created_at, now) >= STUCK_AFTER


def _claim_for_send(db, binding, row, timing, amount, existing):
    """One worker owns the reminder. The database row is the lock."""
    if existing is None:
        return _record(db, binding, row, timing, amount, "sending", retry_key=str(uuid4()))
    key = existing.retry_key or str(uuid4())
    claim = f"claim:{uuid4()}"
    updated = (
        db.query(LineDelivery)
        .filter(
            LineDelivery.id == existing.id,
            LineDelivery.status == existing.status,
            LineDelivery.detail == existing.detail,
        )
        .update(
            {"status": "sending", "detail": claim, "retry_key": key},
            synchronize_session=False,
        )
    )
    db.commit()
    if updated != 1:
        return None
    db.refresh(existing)
    return existing


def _existing_delivery(db, user_id, timing, amount):
    key = reminder_key(timing, amount)
    return (
        db.query(LineDelivery)
        .filter(LineDelivery.user_id == user_id, LineDelivery.reminder_key == key)
        .first()
    )


def record_expired_reminders(db, user_id, now):
    from app.line_recommendations import current_recommendations

    for row, timing, amount in current_recommendations(db, user_id):
        if now - timing <= GRACE:
            continue
        if _existing_delivery(db, user_id, timing, amount) is not None:
            continue
        binding = db.query(LineBinding).filter(LineBinding.user_id == user_id).first()
        if binding is None:
            continue
        _record(db, binding, row, timing, amount, "skipped_past", "grace_expired")


def refresh_quota(db):
    if not line_client.messaging_configured():
        snapshot = LineQuotaSnapshot(note="messaging_not_configured")
        db.add(snapshot)
        db.commit()
        return {"ok": False, "remaining": None, "note": "messaging_not_configured"}
    quota = line_client.read_quota()
    snapshot = LineQuotaSnapshot(
        quota_type=quota.get("type"),
        quota_value=quota.get("value"),
        consumption=quota.get("consumption"),
        remaining=quota.get("remaining"),
        note=None if quota.get("ok") else "quota_unavailable",
    )
    db.add(snapshot)
    db.commit()
    return quota


def dispatch_due_reminders(db, now=None):
    now = now or _now()
    summary = {"checked": 0, "sent": 0, "skipped": 0, "failed": 0}
    if not line_client.sending_enabled():
        summary["disabled"] = True
        summary["emergency_stop"] = line_client.emergency_stopped()
        return summary

    quota = refresh_quota(db)
    remaining = quota.get("remaining")
    quota_type = quota.get("type")
    # "none" is LINE's unlimited plan. Every other response needs a counted remainder.
    if quota_type == "none" and quota.get("ok"):
        quota_ready = True
    elif quota.get("ok") and quota_type == "limited" and isinstance(remaining, int):
        quota_ready = True
    else:
        quota_ready = False
    bindings = db.query(LineBinding).filter(LineBinding.enabled.is_(True)).all()
    for binding in bindings:
        if not line_client.recipient_allowed(binding.line_user_id):
            summary["skipped"] += 1
            continue
        if not quota_ready:
            summary["skipped"] += 1
            summary["quota_unavailable"] = True
            continue
        record_expired_reminders(db, binding.user_id, now)
        for row, timing, amount in due_recommendations(db, binding.user_id, now):
            summary["checked"] += 1
            existing = _existing_delivery(db, binding.user_id, timing, amount)
            if existing is not None and not _can_attempt(existing, now):
                summary["skipped"] += 1
                continue
            current = still_current(db, binding.user_id, timing, amount)
            if current is None:
                if existing is None:
                    _record(db, binding, row, timing, amount, "stale", "recommendation_changed")
                summary["skipped"] += 1
                continue
            row, timing, amount = current
            if now - timing > GRACE:
                if existing is None:
                    _record(db, binding, row, timing, amount, "skipped_past", "grace_expired")
                summary["skipped"] += 1
                continue
            if remaining is not None and remaining <= 0:
                if existing is None:
                    _record(db, binding, row, timing, amount, "quota_exhausted", "monthly_quota_reached")
                summary["skipped"] += 1
                continue
            claimed = _claim_for_send(db, binding, row, timing, amount, existing)
            if claimed is None:
                summary["skipped"] += 1
                continue
            message = build_caffeine_flex(timing, amount, binding.language_code, line_client.public_url())
            try:
                status, _payload = line_client.push_flex(
                    binding.line_user_id, message, claimed.retry_key,
                )
            except Exception:
                claimed.status = "failed"
                claimed.detail = "line_request_failed"
                db.commit()
                summary["failed"] += 1
                continue
            if status in (200, 409):
                claimed.status = "sent"
                claimed.sent_at = _now()
                claimed.detail = None if status == 200 else "line_retry_deduped"
                db.commit()
                summary["sent"] += 1
                if remaining is not None:
                    remaining -= 1
            else:
                claimed.status = "failed"
                claimed.detail = f"line_status_{status}"
                db.commit()
                summary["failed"] += 1
    return summary
