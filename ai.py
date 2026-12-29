"""يربط المساعد بذكاء Claude. اختياري: بدون مفتاح يشتغل المساعد بالإجابات الجاهزة.

المفتاح (API Key) يا في متغيّر البيئة ANTHROPIC_API_KEY، أو في ملف instance/api_key.txt.
مجلد instance مستثنى من GitHub، فلا تكتب المفتاح في أي ملف ثاني.
"""
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

URL = "https://api.anthropic.com/v1/messages"
MODEL = os.environ.get("TECHTRACK_MODEL", "claude-haiku-5-5")


class AIError(Exception):
    def __init__(self, status):
        super().__init__(f"AI error {status}")
        self.status = status


def load_key(folder):
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    path = Path(folder) / "api_key.txt"
    if not key and path.exists():
        key = path.read_text(encoding="utf-8-sig").strip()
    return key


def ask(key, messages):
    body = json.dumps({"model": MODEL, "max_tokens": 900, "messages": messages}).encode()
    request = urllib.request.Request(URL, data=body, headers={
        "content-type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01"})
    try:
        with urllib.request.urlopen(request, timeout=60) as reply:
            parts = json.load(reply).get("content", [])
    except urllib.error.HTTPError as error:
        raise AIError(error.code) from None
    except (OSError, ValueError):
        raise AIError(503) from None
    return "".join(p.get("text", "") for p in parts if p.get("type") == "text")
