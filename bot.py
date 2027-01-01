#!/usr/bin/env python3
"""ربات روبیکا + Xray (VLESS + WebSocket) برای سایت‌هایی مثل Railway."""
import json, os, secrets, subprocess, time, uuid
import urllib.request
from urllib.parse import quote

TOKEN = "DEDIBJ0FZDGMSILJFVFJGHZOUNJRNDREINVUYWAYIGWRCPDNIQATVGOJYIWDWMUX"
PORT = int(os.environ.get("PORT", "8080"))
DOMAIN = os.environ.get("DOMAIN") or os.environ.get("RAILWAY_PUBLIC_DOMAIN", "")
DATA = os.environ.get("DATA", "/data/data.json")
XRAY_CONF = "/tmp/xray.json"
CLAIM = uuid.uuid5(uuid.NAMESPACE_URL, "claim:" + TOKEN).hex[:10]
XRAY = {"p": None}

def load():
    if not os.path.exists(DATA):
        # کانفیگ main از توکن ساخته می‌شود و با دیپلوی مجدد عوض نمی‌شود
        return {"clients": [{"id": str(uuid.uuid5(uuid.NAMESPACE_URL, TOKEN)), "name": "main"}]}
    with open(DATA, encoding="utf-8") as f:
        return json.load(f)

def save(d):
    os.makedirs(os.path.dirname(DATA), exist_ok=True)
    with open(DATA + ".tmp", "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(DATA + ".tmp", DATA)

def active():
    return XRAY["p"] is not None and XRAY["p"].poll() is None

def apply(d):
    conf = {"log": {"loglevel": "warning"}, "outbounds": [{"protocol": "freedom"}], "inbounds": [{
        "listen": "0.0.0.0", "port": PORT, "protocol": "vless",
        "settings": {"decryption": "none", "clients": [{"id": c["id"]} for c in d["clients"]]},
        "streamSettings": {"network": "ws", "wsSettings": {"path": "/ws"}}}]}
    with open(XRAY_CONF, "w") as f:
        json.dump(conf, f)
    if XRAY["p"]:
        XRAY["p"].terminate()
        XRAY["p"].wait(10)
    XRAY["p"] = subprocess.Popen(["xray", "run", "-config", XRAY_CONF])
    time.sleep(1)
    if not active():
        raise RuntimeError("Xray بالا نیامد؛ لاگ سایت را ببینید")

def link(d, c):
    if not DOMAIN:
        return "متغیر DOMAIN را در تنظیمات سایت بگذارید (دامنه بدون https)"
    return (f"vless://{c['id']}@{DOMAIN}:443?encryption=none&security=tls&sni={DOMAIN}"
            f"&fp=chrome&type=ws&host={DOMAIN}&path=%2Fws#{quote(c['name'])}")

def api(method, **body):
    req = urllib.request.Request(f"https://botapi.rubika.ir/v3/{TOKEN}/{method}",
                                 json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.load(r)
    if res.get("status") != "OK":
        raise RuntimeError(f"{method}: {res.get('status')}")
    return res.get("data") or {}

ADD, LIST, DEL, STAT = "ساخت کانفیگ", "کانفیگ‌ها", "حذف کانفیگ", "وضعیت"
MENU = {"resize_keyboard": True, "rows": [
    {"buttons": [{"id": t, "type": "Simple", "button_text": t} for t in row]}
    for row in ((ADD, LIST), (DEL, STAT))]}
WAIT = {"for": None}

def send(chat, text):
    api("sendMessage", chat_id=chat, text=text, chat_keypad=MENU, chat_keypad_type="New")

def handle(chat, sender, text):
    d = load()
    if "owner" not in d:
        if secrets.compare_digest(text.encode(), f"/claim {CLAIM}".encode()):
            d["owner"] = [chat, sender]
            save(d)
            send(chat, "شما مالک ربات شدید.")
        return
    if d["owner"] != [chat, sender]:
        return
    wait, WAIT["for"] = WAIT["for"], None
    if text == ADD:
        WAIT["for"] = "add"
        send(chat, "اسم کانفیگ را بفرست:")
    elif text == LIST:
        for c in d["clients"]:
            send(chat, f"{c['name']}\n{link(d, c)}")
    elif text == DEL:
        WAIT["for"] = "del"
        names = "\n".join(f"{i}. {c['name']}" for i, c in enumerate(d["clients"], 1))
        send(chat, f"شماره کانفیگ را بفرست:\n{names}")
    elif text == STAT:
        send(chat, f"سرویس: {'روشن' if active() else 'خاموش'}\nتعداد کانفیگ: {len(d['clients'])}")
    elif wait == "add" and text:
        c = {"id": str(uuid.uuid4()), "name": text[:30]}
        d["clients"].append(c)
        apply(d)
        save(d)
        send(chat, link(d, c))
    elif wait == "del" and text.isdecimal() and 0 < int(text) <= len(d["clients"]):
        if len(d["clients"]) == 1:
            return send(chat, "آخرین کانفیگ حذف نمی‌شود. اول یکی جدید بساز.")
        c = d["clients"].pop(int(text) - 1)
        apply(d)
        save(d)
        send(chat, f"حذف شد: {c['name']}")
    else:
        send(chat, "از دکمه‌ها استفاده کن.")

def poll():
    d = load()
    res = api("getUpdates", limit=20, **({"offset_id": d["offset"]} if d.get("offset") else {}))
    seen = d.get("seen", [])
    fresh = []
    for u in res.get("updates") or []:
        m = u.get("new_message")
        if u.get("type") == "NewMessage" and m and str(m.get("message_id")) not in seen:
            seen.append(str(m.get("message_id")))
            fresh.append((u["chat_id"], m.get("sender_id"), (m.get("text") or "").strip()))
    d["seen"] = seen[-200:]
    d["offset"] = res.get("next_offset_id") or d.get("offset")
    save(d)  # پیش از اجرا ذخیره می‌شود تا پیامی دوبار اجرا نشود
    for chat, sender, text in fresh:
        try:
            handle(chat, sender, text)
        except Exception as e:
            log(e)
            if load().get("owner") == [chat, sender]:
                send(chat, f"خطا: {e}".replace(TOKEN, "***"))

def log(e):
    print("error:", str(e).replace(TOKEN, "***"), flush=True)

def main():
    apply(load())
    print("domain:", DOMAIN or "(تنظیم نشده)", flush=True)
    if "owner" not in load():
        print(f"به ربات بفرستید:  /claim {CLAIM}", flush=True)
    while True:
        try:
            if not active():
                apply(load())
            poll()
        except Exception as e:
            log(e)
            time.sleep(5)
        time.sleep(2)

if __name__ == "__main__":
    main()
