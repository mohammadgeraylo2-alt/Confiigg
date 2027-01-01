import os
import time

import requests

API = f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}"
owner = None  # اولین کسی که /start بزند صاحب ربات می‌شود


def send(chat, text):
    requests.post(f"{API}/sendMessage", json={"chat_id": chat, "text": text}, timeout=30)


def run_tests(url):
    out = []
    for name, headers in [("بدون لاگین", {}), ("Referer غریبه", {"Referer": "https://evil.example"})]:
        try:
            r = requests.get(url, headers=headers, timeout=15, allow_redirects=False)
        except requests.RequestException:
            out.append(f"{name}: اتصال برقرار نشد")
            continue
        if r.status_code in (401, 403):
            out.append(f"✅ {name}: مسدود شد ({r.status_code})")
            continue
        if r.status_code != 200:
            out.append(f"❔ {name}: کد {r.status_code}، نتیجه نامشخص")
            continue
        out.append(f"❌ {name}: باز شد (200)")
        t = r.text.lower()
        if "#extm3u" not in t and "<mpd" not in t:
            out.append("این مانیفست نیست؛ لینک m3u8 یا mpd بفرست")
            continue
        if "method=aes-128" in t:
            out.append("⚠️ فقط AES-128 است، نه DRM")
        found = [n for n, keys in {
            "Widevine": ("widevine", "edef8ba9"),
            "FairPlay": ("skd://",),
            "PlayReady": ("playready", "9a04f079"),
        }.items() if any(k in t for k in keys)]
        out.append("نشانه‌ی DRM: " + ("، ".join(found) or "در این فایل دیده نشد"))
    return "\n".join(out)


def handle(msg):
    global owner
    chat = msg["chat"]["id"]
    text = msg.get("text", "").strip()
    if msg["chat"]["type"] != "private":
        return
    if owner is None and text == "/start":
        owner = chat
    if chat != owner:
        send(chat, "اول /start بزن. اگر ربات صاحب دارد، دسترسی نداری.")
    elif text.startswith("https://"):
        send(chat, run_tests(text))
    else:
        send(chat, "لینک m3u8 یا mpd ویدیوی سایت خودت را بفرست.")


offset = 0
while True:
    try:
        data = requests.get(f"{API}/getUpdates", params={"offset": offset, "timeout": 30}, timeout=40).json()
        for update in data.get("result", []):
            offset = update["update_id"] + 1
            if "message" in update:
                handle(update["message"])
        if not data.get("ok"):
            print("Telegram error:", data.get("description"))
            time.sleep(5)
    except Exception as e:
        print("Error:", type(e).__name__)  # متن خطا توکن را دارد، چاپ نمی‌شود
        time.sleep(5)
