#!/usr/bin/env python3
"""Pi-hole LCD (480x320): activity rings. Blocked share, CPU, memory and temperature as nested rings."""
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
BG  = (0, 0, 0)
FG  = (240, 240, 244)
DIM = (140, 140, 150)
# (label, colour, track colour)
RINGS = [("BLOCKED", (250, 17, 79), (54, 8, 22)), ("CPU", (166, 255, 0), (34, 54, 0)),
         ("MEMORY", (0, 214, 255), (0, 44, 54)), ("TEMP", (255, 159, 10), (54, 34, 4))]
font_tiny, font_small, font, font_mid, font_big = F(11), F(13), F(15), F(20), F(30)
CX, CY, R0, TH, GAP = 156, 166, 136, 24, 5

def ring(draw, r, th, pct, col, track):
    box = (CX - r, CY - r, CX + r, CY + r)
    draw.ellipse(box, outline=track, width=th)
    pct = max(0.0, min(100.0, pct))
    if pct <= 0:
        return
    end = -90 + 360 * pct / 100
    draw.arc(box, -90, end, fill=col, width=th)
    # round caps at both ends of the filled part
    rm = r - th / 2
    for a in (-90, end):
        t = math.radians(a)
        x, y = CX + math.cos(t) * rm, CY + math.sin(t) * rm
        draw.ellipse((x - th / 2, y - th / 2, x + th / 2, y + th / 2), fill=col)

def draw_screen(stats):
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)
    cpu, mem, temp = get_cpu(), get_mem(), get_temp()
    blk = stats["blocked_pct"] if stats else 0.0
    values = [(blk, f"{blk:.1f}%", f"{stats['blocked']:,} of {stats['total']:,}" if stats else "—"),
              (cpu, f"{cpu:.0f}%", "processor"), (mem, f"{mem:.0f}%", "in use"),
              (temp / 85 * 100, f"{temp:.0f}°C", "of 85°C")]
    for i, ((label, col, track), (pct, _, _)) in enumerate(zip(RINGS, values)):
        ring(draw, R0 - i * (TH + GAP), TH, pct, col, track)
    draw.text((CX, CY - 2), datetime.now().strftime("%H:%M"), fill=FG, font=font_mid, anchor="ms")
    draw.text((CX, CY + 14), datetime.now().strftime("%a %d"), fill=DIM, font=font_tiny, anchor="ms")

    x, y = 318, 22
    for (label, col, _), (_, value, sub) in zip(RINGS, values):
        draw.text((x, y), label, fill=col, font=font_small)
        draw.text((x, y + 16), value, fill=FG, font=font_big)
        draw.text((x, y + 50), fit(draw, sub, font_tiny, WIDTH - x - 10), fill=DIM, font=font_tiny)
        y += 72
    draw.text((10, HEIGHT - 10), get_hostname(), fill=DIM, font=font_small, anchor="ls")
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
