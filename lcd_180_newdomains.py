#!/usr/bin/env python3
"""Pi-hole LCD (480x320): new today. Domains your network looked up today for the first time in a week."""
import time, sqlite3, socket, math, psutil
from PIL import Image, ImageDraw, ImageFont
from datetime import datetime

# --- CONFIG ---
import os
FB_DEV = os.environ.get("LCD_FB_DEV", "/dev/fb1")
WIDTH, HEIGHT = 480, 320
DB_PATH = "/etc/pihole/pihole-FTL.db"
UPDATE_INTERVAL = 4
STATS_TTL = 30           # query the database at most this often (seconds)

# Every Pi-hole status that means "blocked"; "today" starts at local midnight
BLOCKED = "status IN (1,4,5,6,7,8,9,10,11,15,16)"
TODAY = "strftime('%s','now','localtime','start of day','utc')"

# --- SYSTEM ---
def get_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]; s.close(); return ip
    except: return "N/A"

def get_hostname(): return socket.gethostname()

def get_temp():
    try: return int(open("/sys/class/thermal/thermal_zone0/temp").read()) / 1000
    except: return 0

def get_cpu(): return psutil.cpu_percent()

def get_mem(): return psutil.virtual_memory().percent

def get_uptime_short():
    """'12d 7h' when up for days, otherwise '7h 43m'."""
    try:
        t = int(float(open("/proc/uptime").read().split()[0]))
        d, h, m = t // 86400, (t // 3600) % 24, (t // 60) % 60
        return f"{d}d {h}h" if d else f"{h}h {m}m"
    except: return "N/A"

def query(sql, args=()):
    conn = sqlite3.connect(DB_PATH, timeout=5)
    try: return conn.execute(sql, args).fetchall()
    finally: conn.close()

def client_names():
    try: return dict(query("SELECT ip, name FROM client_by_id WHERE name IS NOT NULL AND name != ''"))
    except sqlite3.Error: return {}

# --- PIHOLE ---
def get_stats():
    try:
        (total, blocked, clients, last), = query(
            f"SELECT COUNT(*), SUM(CASE WHEN {BLOCKED} THEN 1 ELSE 0 END), COUNT(DISTINCT client),"
            f" (SELECT domain FROM queries WHERE {BLOCKED} ORDER BY timestamp DESC LIMIT 1)"
            f" FROM queries WHERE timestamp >= {TODAY}")
        total, blocked = total or 0, blocked or 0
        return {"total": total, "blocked": blocked, "clients": clients or 0,
                "blocked_pct": blocked / total * 100 if total else 0.0,
                "last_blocked": last or "—"}
    except Exception as e:
        print(e); return None

# --- HELPERS ---
def text_w(draw, s, f): return draw.textlength(s, font=f)

def fit(draw, s, f, maxw):
    """Trim s with an ellipsis so it fits maxw pixels."""
    if text_w(draw, s, f) <= maxw: return s
    while s and text_w(draw, s + "…", f) > maxw: s = s[:-1]
    return s + "…"

def panel(draw, box, fill, r=6):
    # rounded_rectangle needs Pillow >= 8.2; fall back to square corners
    if hasattr(draw, "rounded_rectangle"): draw.rounded_rectangle(box, radius=r, fill=fill)
    else: draw.rectangle(box, fill=fill)

def _every(seconds, fn):
    cache = {}
    def wrapper(*args):
        hit = cache.get(args)
        if hit is None or time.time() - hit[0] >= seconds:
            hit = cache[args] = (time.time(), fn(*args))
        return hit[1]
    return wrapper

FONT_PATH = "/usr/share/fonts/truetype/roboto/Roboto-Bold.ttf"
def F(size): return ImageFont.truetype(FONT_PATH, size)

# --- DATA ---
LOOKBACK_DAYS = 7

def midnight():
    """Local midnight today, as a Unix timestamp."""
    return int(time.mktime(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timetuple()))

_known = {"day": None, "domains": set()}

def known_domains(start):
    """Every domain seen in the week before start. It only changes at midnight, so it is
    worked out once a day: the one heavy query this dashboard makes."""
    if _known["day"] != start:
        _known["domains"] = {d for d, in query("SELECT DISTINCT domain FROM queries WHERE timestamp >= ? AND timestamp < ?",
                                               (start - LOOKBACK_DAYS * 86400, start))}
        _known["day"] = start
    return _known["domains"]

def get_new():
    """(count, [(first seen, domain, queries, blocked?, first client)]) newest first."""
    start = midnight()
    try:
        known = known_domains(start)
        rows = query(f"SELECT domain, MIN(timestamp), COUNT(*), MAX(CASE WHEN {BLOCKED} THEN 1 ELSE 0 END)"
                     " FROM queries WHERE timestamp >= ? GROUP BY domain", (start,))
    except Exception as e:
        print(e); return None
    fresh = sorted((r for r in rows if r[0] not in known), key=lambda r: -r[1])
    names = client_names()
    out = []
    for d, first, n, b in fresh[:9]:
        try:
            (ip,), = query("SELECT client FROM queries WHERE domain = ? AND timestamp = ? LIMIT 1", (d, first))
        except Exception:
            ip = ""
        out.append((first, d, n, bool(b), names.get(ip, ip)))
    return len(fresh), out

get_new = _every(60, get_new)

# --- DRAW ---
BG     = (12, 12, 16)
PANEL  = (24, 26, 34)
FG     = (232, 234, 238)
DIM    = (130, 136, 150)
AMBER  = (255, 193, 7)
RED    = (239, 83, 80)
GREEN  = (102, 187, 106)
font_tiny, font_small, font, font_mid, font_big = F(10), F(12), F(14), F(16), F(34)

def draw_screen(stats):
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)
    res = get_new()
    count, items = res if res else (0, [])
    # header
    draw.rectangle((0, 0, WIDTH, 52), fill=PANEL)
    draw.text((12, 44), f"{count}", fill=AMBER, font=font_big, anchor="ls")
    cw = text_w(draw, f"{count}", font_big)
    draw.text((20 + cw, 22), "NEW DOMAINS TODAY", fill=FG, font=font_mid)
    draw.text((20 + cw, 40), f"not seen in the {LOOKBACK_DAYS} days before", fill=DIM, font=font_tiny)
    draw.text((WIDTH - 12, 22), datetime.now().strftime("%H:%M"), fill=FG, font=font_mid, anchor="ra")
    draw.text((WIDTH - 12, 40), get_hostname(), fill=DIM, font=font_tiny, anchor="ra")
    if not items:
        msg = "Nothing new yet today" if res else "Can't read the Pi-hole database"
        draw.text((WIDTH // 2, 180), msg, fill=DIM, font=font, anchor="mm")
        return img
    y = 62
    for first, d, n, blocked, who in items:
        draw.text((12, y + 4), datetime.fromtimestamp(first).strftime("%H:%M"), fill=DIM, font=font_small)
        tag = "BLOCKED" if blocked else "allowed"
        tw = text_w(draw, tag, font_tiny) + 12
        panel(draw, (WIDTH - 12 - tw, y + 3, WIDTH - 12, y + 19), (70, 24, 24) if blocked else (24, 52, 30), r=4)
        draw.text((WIDTH - 12 - tw / 2, y + 11), tag, fill=RED if blocked else GREEN, font=font_tiny, anchor="mm")
        right = WIDTH - 24 - tw
        meta = f"{n}× · {who}" if who else f"{n}×"
        mw = min(text_w(draw, meta, font_tiny), 120)
        draw.text((58, y + 3), fit(draw, d, font, right - 58 - mw - 10), fill=FG, font=font)
        draw.text((right, y + 6), fit(draw, meta, font_tiny, 120), fill=DIM, font=font_tiny, anchor="ra")
        draw.line((12, y + 25, WIDTH - 12, y + 25), fill=(30, 32, 42))
        y += 28
    if count > len(items):
        draw.text((12, HEIGHT - 8), f"+ {count - len(items)} more today", fill=DIM, font=font_tiny, anchor="ls")
    return img

# --- FB ---
from PIL import ImageChops

# RGB565 split into its high and low byte, per channel (lookup tables)
_R_HI = [v & 0xF8 for v in range(256)]
_G_HI = [v >> 5 for v in range(256)]
_G_LO = [(v & 0x1C) << 3 for v in range(256)]
_B_LO = [v >> 3 for v in range(256)]
FB_REFRESH = 60          # rewrite an unchanged frame at least this often (seconds)
_last_frame, _last_write = None, 0.0

def write_fb(img):
    """Send img to the framebuffer as little-endian RGB565 in a single write.
    Unchanged frames are skipped (but rewritten every FB_REFRESH seconds)."""
    global _last_frame, _last_write
    r, g, b = img.convert("RGB").split()
    hi = ImageChops.add(r.point(_R_HI), g.point(_G_HI))
    lo = ImageChops.add(g.point(_G_LO), b.point(_B_LO))
    frame = Image.merge("LA", (lo, hi)).tobytes()
    if frame == _last_frame and time.time() - _last_write < FB_REFRESH:
        return
    with open(FB_DEV, "wb") as f:
        f.write(frame)
    _last_frame, _last_write = frame, time.time()

get_stats = _every(STATS_TTL, get_stats)
get_ip = _every(300, get_ip)

# --- LOOP ---
if __name__ == "__main__":
    psutil.cpu_percent()                 # the first reading is always 0
    while True:
        write_fb(draw_screen(get_stats()))
        time.sleep(UPDATE_INTERVAL)
