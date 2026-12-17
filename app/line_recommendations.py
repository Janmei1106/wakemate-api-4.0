"""Select the same current recommendation rows the app would show, without recalculating."""
from datetime import datetime, timedelta, timezone

from app.line_flex import reminder_key
from app.models import RecommendationsCaffeine

GRACE = timedelta(minutes=10)


def _utc(value):
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _version_time(row):
    for value in (row.updated_at, row.source_data_latest_at):
        parsed = _utc(value)
        if parsed is not None:
            return parsed
    return None


def _amount(value):
    if value is None:
        return None
    try:
        amount = int(round(float(value)))
    except (TypeError, ValueError):
        return None
    if amount <= 0 or amount > 500:
        return None
    return amount


def current_recommendations(db, user_id):
    """Read active rows from the latest stored recommendation batch."""
    rows = (
        db.query(RecommendationsCaffeine)
        .filter(RecommendationsCaffeine.user_id == user_id)
        .filter(RecommendationsCaffeine.is_active.is_(True))
        .all()
    )
    usable = []
    for row in rows:
        amount = _amount(row.recommended_caffeine_amount)
        timing = _utc(row.recommended_caffeine_intake_timing)
        if amount is None or timing is None:
            continue
        usable.append((row, timing, amount))
    if not usable:
        return []

    latest_source = max(
        (_utc(row.source_data_latest_at) for row, _, _ in usable if row.source_data_latest_at is not None),
        default=None,
    )
    if latest_source is not None:
        usable = [
            item for item in usable
            if _utc(item[0].source_data_latest_at) == latest_source
        ]
    if not usable:
        return []

    # Match GET /recommendations/: every active row from the latest source
    # batch. One Taipei minute still produces one reminder, using the newest row.
    chosen = {}
    for row, timing, amount in usable:
        key = reminder_key(timing, amount)
        previous = chosen.get(key)
        if previous is None or (_version_time(row) or datetime.min.replace(tzinfo=timezone.utc)) >= (
            _version_time(previous[0]) or datetime.min.replace(tzinfo=timezone.utc)
        ):
            chosen[key] = (row, timing, amount)
    return list(chosen.values())


def due_recommendations(db, user_id, now):
    due = []
    for row, timing, amount in current_recommendations(db, user_id):
        delay = now - timing
        if delay < timedelta(0):
            continue
        if delay <= GRACE:
            due.append((row, timing, amount))
    return due


def still_current(db, user_id, timing, amount):
    key = reminder_key(timing, amount)
    for row, current_timing, current_amount in current_recommendations(db, user_id):
        if reminder_key(current_timing, current_amount) == key:
            return row, current_timing, current_amount
    return None
