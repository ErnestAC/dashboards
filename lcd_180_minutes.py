#!/usr/bin/env python3
"""Pi-hole LCD (480x320): today minute by minute. One cell per minute, brighter when busier, redder when more was blocked."""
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
def midnight():
    """Local midnight today, as a Unix timestamp."""
    return int(time.mktime(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timetuple()))

def get_minutes():
    """{minute of the day: (queries, blocked)} for today."""
    start = midnight()
    out = {}
    try:
        for m, n, b in query(f"SELECT (timestamp - ?) / 60, COUNT(*), SUM(CASE WHEN {BLOCKED} THEN 1 ELSE 0 END)"
                             " FROM queries WHERE timestamp >= ? GROUP BY 1", (start, start)):
            if 0 <= m < 1440:
                out[m] = (n, b or 0)
    except Exception as e:
        print(e)
    return out

get_minutes = _every(STATS_TTL, get_minutes)

# --- DRAW ---
BG    = (9, 10, 14)
EMPTY = (22, 25, 32)        # minutes with no queries
LATER = (14, 16, 21)        # minutes still to come
LOW   = (24, 58, 92)
HIGH  = (120, 200, 255)
HOT   = (255, 90, 80)
FG    = (230, 232, 236)
DIM   = (130, 138, 150)
PANEL = (23, 27, 35)
font_tiny, font_small, font, font_mid = F(9), F(12), F(14), F(16)
GX, GY, CW, CH = 30, 34, 5, 11      # 60 columns x 24 rows

def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))

def draw_screen(stats):
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)
    mins = get_minutes()
    now = datetime.now()
    now_m = now.hour * 60 + now.minute
    draw.text((10, 8), "TODAY, MINUTE BY MINUTE", fill=FG, font=font_mid)
    peak = max((n for n, _ in mins.values()), default=0) or 1
    for m in range(1440):
        h, mm = divmod(m, 60)
        x, y = GX + mm * CW, GY + h * CH
        if m > now_m:
            col = LATER
        elif m not in mins:
            col = EMPTY
        else:
            n, b = mins[m]
            col = lerp(LOW, HIGH, n / peak)
            col = lerp(col, HOT, max(0.0, b / n - 0.5) * 2)   # red only where most was blocked
        draw.rectangle((x, y, x + CW - 2, y + CH - 2), fill=col)
    # now marker and hour labels
    h, mm = divmod(now_m, 60)
    draw.rectangle((GX + mm * CW - 1, GY + h * CH - 1, GX + mm * CW + CW - 1, GY + h * CH + CH - 1), outline=FG)
    for h in range(0, 24, 3):
        draw.text((GX - 5, GY + h * CH + CH / 2 - 1), f"{h:02d}", fill=DIM, font=font_tiny, anchor="rm")
    for mm in (0, 15, 30, 45):
        draw.text((GX + mm * CW, GY + 24 * CH + 3), f":{mm:02d}", fill=DIM, font=font_tiny, anchor="la")

    # side panel
    x0, x1 = 338, WIDTH - 10
    panel(draw, (x0, 34, x1, HEIGHT - 10), PANEL)
    busiest = max(mins, key=lambda m: mins[m][0]) if mins else None
    active = sum(1 for m in mins if m <= now_m)
    s = stats or {"total": 0, "blocked_pct": 0.0}
    rows = [("QUERIES TODAY", f"{s['total']:,}", FG),
            ("BUSIEST MINUTE", f"{busiest // 60:02d}:{busiest % 60:02d}" if busiest is not None else "—", HIGH),
            ("ITS QUERIES", f"{mins[busiest][0]}" if busiest is not None else "—", FG),
            ("MINUTES WITH ANY", f"{active / max(1, now_m + 1) * 100:.0f}%", FG),
            ("BLOCKED", f"{s['blocked_pct']:.1f}%", HOT)]
    y = 44
    for label, value, col in rows:
        draw.text((x0 + 10, y), label, fill=DIM, font=font_tiny)
        draw.text((x0 + 10, y + 12), value, fill=col, font=font_mid)
        y += 44
    # colour key
    for i in range(10):
        draw.rectangle((x0 + 10 + i * 11, HEIGHT - 38, x0 + 19 + i * 11, HEIGHT - 30), fill=lerp(LOW, HIGH, i / 9))
    draw.text((x0 + 10, HEIGHT - 18), "quiet", fill=DIM, font=font_tiny, anchor="ls")
    draw.text((x0 + 119, HEIGHT - 18), "busy", fill=DIM, font=font_tiny, anchor="rs")
    draw.rectangle((x0 + 10, HEIGHT - 52, x0 + 18, HEIGHT - 44), fill=HOT)
    draw.text((x0 + 22, HEIGHT - 44), "mostly blocked", fill=DIM, font=font_tiny, anchor="ls")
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
