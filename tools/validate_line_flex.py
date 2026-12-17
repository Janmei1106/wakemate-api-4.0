"""Validate caffeine Flex Message JSON with LINE's official validate endpoint.

Requires LINE_CHANNEL_ACCESS_TOKEN in the environment. The token is never printed.
"""
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.line_flex import build_caffeine_flex


def validate(message):
    token = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
    if not token:
        raise SystemExit("LINE_CHANNEL_ACCESS_TOKEN is not set")
    body = json.dumps({"messages": [message]}).encode("utf-8")
    request = urllib.request.Request(
        "https://api.line.me/v2/bot/message/validate/push",
        data=body,
        method="POST",
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", errors="replace")


def main():
    timing = datetime(2026, 12, 14, 5, 30, tzinfo=timezone.utc)
    failed = False
    for language in ("zh", "en", "id"):
        message = build_caffeine_flex(timing, 50, language)
        status, payload = validate(message)
        print(f"{language} status={status}")
        if status != 200:
            failed = True
            print(payload)
    if failed:
        raise SystemExit(1)
    print("flex validation passed")


if __name__ == "__main__":
    main()
