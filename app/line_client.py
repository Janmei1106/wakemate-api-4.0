"""LINE HTTP calls. Secrets come only from environment variables."""
import json
import os
import urllib.error
import urllib.parse
import urllib.request


def login_configured():
    return bool(
        os.getenv("LINE_LOGIN_CHANNEL_ID", "").strip()
        and os.getenv("LINE_LOGIN_CHANNEL_SECRET", "").strip()
        and os.getenv("LINE_LOGIN_CALLBACK_URL", "").strip()
    )


def messaging_configured():
    return bool(os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "").strip())


def emergency_stopped():
    return os.getenv("LINE_EMERGENCY_STOP", "false").lower() == "true"


def sending_enabled():
    if emergency_stopped():
        return False
    return os.getenv("LINE_SEND_ENABLED", "false").lower() == "true" and messaging_configured()


def recipient_allowed(line_user_id):
    if os.getenv("LINE_ALLOW_ALL_USERS", "false").lower() == "true":
        return True
    allowed = {
        item.strip()
        for item in os.getenv("LINE_TEST_ALLOWLIST", "").split(",")
        if item.strip()
    }
    return bool(line_user_id) and line_user_id in allowed


def callback_url():
    return os.getenv("LINE_LOGIN_CALLBACK_URL", "").strip()


def public_url():
    return os.getenv("WAKEMATE_PUBLIC_URL", "https://wakemate.wakemateok.workers.dev").strip()


def authorize_url(state):
    query = urllib.parse.urlencode({
        "response_type": "code",
        "client_id": os.getenv("LINE_LOGIN_CHANNEL_ID", "").strip(),
        "redirect_uri": callback_url(),
        "state": state,
        "scope": "profile openid",
        "bot_prompt": "aggressive",
    })
    return "https://access.line.me/oauth2/v2.1/authorize?" + query


def _request(method, url, headers=None, body=None, timeout=15):
    data = None if body is None else body
    request = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            return response.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            payload = {"message": raw[:180]}
        return error.code, payload


def exchange_code(code):
    body = urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": callback_url(),
        "client_id": os.getenv("LINE_LOGIN_CHANNEL_ID", "").strip(),
        "client_secret": os.getenv("LINE_LOGIN_CHANNEL_SECRET", "").strip(),
    }).encode("utf-8")
    status, payload = _request(
        "POST",
        "https://api.line.me/oauth2/v2.1/token",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        body=body,
    )
    if status != 200 or not payload.get("access_token"):
        raise RuntimeError("line_token_exchange_failed")
    return payload["access_token"]


def fetch_profile(access_token):
    status, payload = _request(
        "GET",
        "https://api.line.me/v2/profile",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    user_id = payload.get("userId") if isinstance(payload, dict) else None
    if status != 200 or not isinstance(user_id, str) or not user_id:
        raise RuntimeError("line_profile_failed")
    return user_id


def _auth_headers():
    return {
        "Authorization": "Bearer " + os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "").strip(),
        "Content-Type": "application/json",
    }


def read_quota():
    token_headers = {"Authorization": "Bearer " + os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "").strip()}
    quota_status, quota = _request("GET", "https://api.line.me/v2/bot/message/quota", headers=token_headers)
    used_status, used = _request("GET", "https://api.line.me/v2/bot/message/quota/consumption", headers=token_headers)
    if quota_status != 200 or used_status != 200:
        return {"ok": False, "type": None, "value": None, "consumption": None, "remaining": None}
    quota_type = quota.get("type")
    value = quota.get("value")
    consumption = used.get("totalUsage")
    remaining = None
    if quota_type == "limited" and isinstance(value, int) and isinstance(consumption, int):
        remaining = value - consumption
    return {
        "ok": True,
        "type": quota_type,
        "value": value if isinstance(value, int) else None,
        "consumption": consumption if isinstance(consumption, int) else None,
        "remaining": remaining,
    }


def push_flex(line_user_id, message, retry_key=None):
    if not sending_enabled():
        raise RuntimeError("line_sending_disabled")
    if not recipient_allowed(line_user_id):
        raise RuntimeError("line_recipient_not_allowed")
    headers = _auth_headers()
    # LINE treats the same key within 24 hours as one push and answers 409.
    if retry_key:
        headers["X-Line-Retry-Key"] = retry_key
    body = json.dumps({"to": line_user_id, "messages": [message]}).encode("utf-8")
    status, payload = _request(
        "POST",
        "https://api.line.me/v2/bot/message/push",
        headers=headers,
        body=body,
    )
    return status, payload
