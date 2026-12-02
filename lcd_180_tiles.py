#!/usr/bin/env python3
"""Pi-hole LCD (480x320): bold colour tiles, one number each, in a metro-style grid."""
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

# --- DRAW ---
BG     = (14, 14, 18)
WHITE  = (255, 255, 255)
SOFT   = (255, 255, 255, 170)
BLUE   = (21, 101, 192)
RED    = (198, 40, 40)
ORANGE = (239, 108, 0)
GREEN  = (46, 125, 50)
PURPLE = (106, 27, 154)
TEAL   = (0, 121, 107)
SLATE  = (55, 71, 79)
font_label, font_small, font, font_num, font_mid, font_big, font_huge = F(11), F(13), F(16), F(22), F(26), F(40), F(52)
G = 6                     # gap between tiles

def tile(draw, box, col, label, value, vfont, sub=None):
    x0, y0, x1, y1 = box
    draw.rectangle(box, fill=col)
    draw.text((x0 + 10, y0 + 8), fit(draw, label, font_label, x1 - x0 - 20), fill=(255, 255, 255, 190),
              font=font_label)
    draw.text((x0 + 10, y1 - 8 - (22 if sub else 0)), fit(draw, value, vfont, x1 - x0 - 20),
              fill=WHITE, font=vfont, anchor="ls")
    if sub:
        draw.text((x0 + 10, y1 - 8), fit(draw, sub, font_small, x1 - x0 - 20), fill=(255, 255, 255, 200),
                  font=font_small, anchor="ls")

def draw_screen(stats):
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img, "RGBA")
    now = datetime.now()
    cpu, temp, mem = get_cpu(), get_temp(), get_mem()
    s = stats or {"total": 0, "blocked": 0, "clients": 0, "blocked_pct": 0.0, "last_blocked": "—"}

    # columns: 0..236 | 242..358 | 364..480 ; rows: 0..150 | 156..236 | 242..320
    c = [(G, 236), (242, 358), (364, WIDTH - G)]
    r = [(G, 150), (156, 236), (242, HEIGHT - G)]
    tile(draw, (c[0][0], r[0][0], c[0][1], r[0][1]), BLUE, "QUERIES TODAY", f"{s['total']:,}", font_huge,
         f"{s['total'] - s['blocked']:,} allowed")
    tile(draw, (c[1][0], r[0][0], c[2][1], r[0][1] - 58), SLATE, now.strftime("%A").upper(),
         now.strftime("%H:%M"), font_big)
    tile(draw, (c[1][0], r[0][1] - 52, c[2][1], r[0][1]), SLATE,
         f"{get_hostname().upper()} · UP {get_uptime_short().upper()}", get_ip(), font)
    tile(draw, (c[0][0], r[1][0], c[0][1] - 116, r[1][1]), RED, "BLOCKED", f"{s['blocked']:,}", font_mid)
    tile(draw, (c[0][1] - 110, r[1][0], c[0][1], r[1][1]), ORANGE, "BLOCKED %", f"{s['blocked_pct']:.1f}%", font_num)
    tile(draw, (c[1][0], r[1][0], c[1][1], r[1][1]), GREEN, "CLIENTS", f"{s['clients']}", font_mid)
    tile(draw, (c[2][0], r[1][0], c[2][1], r[1][1]), PURPLE, "TEMP", f"{temp:.0f}°C", font_mid)
    tile(draw, (c[0][0], r[2][0], c[1][1], r[2][1]), (120, 30, 30), "LAST BLOCKED", s["last_blocked"], font)
    tile(draw, (c[2][0], r[2][0], c[2][1], r[2][1]), TEAL, "CPU · MEM", f"{cpu:.0f}% · {mem:.0f}%", font_small)
    # blocked share as a strip along the bottom of the queries tile
    x0, x1, y = c[0][0], c[0][1], r[0][1] - 4
    draw.rectangle((x0, y, x1, r[0][1]), fill=(255, 255, 255, 50))
    draw.rectangle((x0, y, x0 + (x1 - x0) * s["blocked_pct"] / 100, r[0][1]), fill=(255, 255, 255, 220))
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
