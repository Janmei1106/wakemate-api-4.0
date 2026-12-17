"""Build the single caffeine-reminder Flex Message from an existing model result."""
from datetime import datetime, timedelta, timezone

TAIPEI = timezone(timedelta(hours=8))
PUBLIC_URL = "https://wakemate.wakemateok.workers.dev"

_COPY = {
    "zh": {
        "title": "☕ 咖啡因攝取提醒",
        "time_label": "建議攝取時間",
        "amount_label": "建議咖啡因量",
        "button": "前往 WakeMate",
        "alt": "WakeMate 咖啡因提醒｜{time} 建議攝取 {amount} mg 咖啡因",
    },
    "en": {
        "title": "☕ Caffeine intake reminder",
        "time_label": "Recommended time",
        "amount_label": "Recommended caffeine amount",
        "button": "Open WakeMate",
        "alt": "WakeMate caffeine reminder｜{time} recommended {amount} mg caffeine",
    },
    "id": {
        "title": "☕ Pengingat asupan kafein",
        "time_label": "Waktu asupan yang disarankan",
        "amount_label": "Jumlah kafein yang disarankan",
        "button": "Buka WakeMate",
        "alt": "Pengingat kafein WakeMate｜{time} disarankan {amount} mg kafein",
    },
}


def normalize_language(value):
    code = (value or "zh").strip().lower().replace("-", "_")
    if code.startswith("en"):
        return "en"
    if code.startswith("id"):
        return "id"
    return "zh"


def taipei_clock(value):
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    local = value.astimezone(TAIPEI)
    return local.strftime("%H:%M"), local


def reminder_key(timing, amount=None):
    _, local = taipei_clock(timing)
    minute = local.replace(second=0, microsecond=0)
    return minute.strftime("%Y-%m-%dT%H:%M")


def build_caffeine_flex(timing, amount, language_code, public_url=None):
    language = normalize_language(language_code)
    copy = _COPY[language]
    clock, _ = taipei_clock(timing)
    dose = int(amount)
    url = (public_url or PUBLIC_URL).rstrip("/")
    alt = copy["alt"].format(time=clock, amount=dose)
    return {
        "type": "flex",
        "altText": alt[:400],
        "contents": {
            "type": "bubble",
            "styles": {
                "body": {"backgroundColor": "#FFFFFF"},
                "footer": {"backgroundColor": "#FFFFFF"},
            },
            "body": {
                "type": "box",
                "layout": "vertical",
                "paddingAll": "0px",
                "backgroundColor": "#FFFFFF",
                "contents": [
                    {
                        "type": "box",
                        "layout": "vertical",
                        "height": "6px",
                        "backgroundColor": "#FFAD24",
                        "contents": [
                            {
                                "type": "text",
                                "text": " ",
                                "size": "xxs",
                                "color": "#FFAD24",
                            }
                        ],
                    },
                    {
                        "type": "box",
                        "layout": "vertical",
                        "paddingAll": "16px",
                        "contents": [
                            {
                                "type": "text",
                                "text": copy["title"],
                                "weight": "bold",
                                "size": "lg",
                                "color": "#60371F",
                                "wrap": True,
                            },
                            {
                                "type": "box",
                                "layout": "horizontal",
                                "margin": "lg",
                                "contents": [
                                    {
                                        "type": "box",
                                        "layout": "vertical",
                                        "flex": 1,
                                        "contents": [
                                            {
                                                "type": "text",
                                                "text": copy["time_label"],
                                                "size": "sm",
                                                "color": "#777777",
                                                "wrap": True,
                                            },
                                            {
                                                "type": "text",
                                                "text": clock,
                                                "size": "xl",
                                                "weight": "bold",
                                                "color": "#60371F",
                                                "wrap": True,
                                            },
                                        ],
                                    },
                                    {
                                        "type": "box",
                                        "layout": "vertical",
                                        "flex": 1,
                                        "contents": [
                                            {
                                                "type": "text",
                                                "text": copy["amount_label"],
                                                "size": "sm",
                                                "color": "#777777",
                                                "wrap": True,
                                            },
                                            {
                                                "type": "text",
                                                "text": f"{dose} mg",
                                                "size": "xl",
                                                "weight": "bold",
                                                "color": "#60371F",
                                                "wrap": True,
                                            },
                                        ],
                                    },
                                ],
                            },
                        ],
                    },
                ],
            },
            "footer": {
                "type": "box",
                "layout": "vertical",
                "paddingAll": "16px",
                "contents": [
                    {"type": "separator", "color": "#E6E6E6"},
                    {
                        "type": "box",
                        "layout": "vertical",
                        "margin": "md",
                        "backgroundColor": "#FFAD24",
                        "cornerRadius": "md",
                        "paddingAll": "12px",
                        "action": {
                            "type": "uri",
                            "label": copy["button"],
                            "uri": url,
                        },
                        "contents": [
                            {
                                "type": "text",
                                "text": copy["button"],
                                "align": "center",
                                "weight": "bold",
                                "color": "#60371F",
                                "wrap": True,
                            }
                        ],
                    },
                ],
            },
        },
    }
