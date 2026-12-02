#!/usr/bin/env python3
"""Pi-hole LCD (480x320): how fast DNS answers today: average, median, slowest 5%, a histogram and the hourly trend."""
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
# histogram buckets, upper edge in milliseconds
BUCKETS = [(1, "<1"), (5, "1-5"), (10, "5-10"), (20, "10-20"), (50, "20-50"), (100, "50-100"),
           (250, "100-250"), (float("inf"), ">250")]

def get_latency():
    """Reply times (ms) of today's answered queries: summary, histogram, hourly averages."""
    try:
        rows = query(f"SELECT timestamp, reply_time FROM queries WHERE timestamp >= {TODAY}"
                     " AND reply_time IS NOT NULL AND reply_time >= 0")
    except Exception as e:
        print(e); return None
    if not rows:
        return None
    ms = sorted(r * 1000 for _, r in rows)
    hist = [0] * len(BUCKETS)
    for v in ms:
        hist[next(i for i, (edge, _) in enumerate(BUCKETS) if v < edge)] += 1
    now = int(time.time()); start = now - now % 3600 - 23 * 3600
    sums = [[0.0, 0] for _ in range(24)]
    for ts, r in query("SELECT timestamp, reply_time FROM queries WHERE timestamp >= ?"
                       " AND reply_time IS NOT NULL AND reply_time >= 0", (start,)):
        h = (ts - start) // 3600
        if 0 <= h < 24:
            sums[h][0] += r * 1000; sums[h][1] += 1
    return {"n": len(ms), "avg": sum(ms) / len(ms), "median": ms[len(ms) // 2],
            "p95": ms[min(len(ms) - 1, int(len(ms) * 0.95))], "hist": hist,
            "hourly": [s / n if n else None for s, n in sums]}

get_latency = _every(STATS_TTL, get_latency)

# --- DRAW ---
BG    = (10, 12, 16)
PANEL = (23, 27, 35)
GRID  = (38, 44, 56)
FG    = (230, 232, 236)
DIM   = (130, 138, 150)
CYAN  = (38, 198, 218)
GREEN = (102, 187, 106)
AMBER = (255, 183, 77)
RED   = (239, 83, 80)
font_tiny, font_small, font, font_mid, font_big = F(10), F(12), F(14), F(16), F(28)

def speed_color(ms):
    return GREEN if ms < 20 else AMBER if ms < 100 else RED

def fmt(ms):
    return f"{ms:.1f} ms" if ms < 100 else f"{ms:.0f} ms"

def draw_screen(stats):
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)
    lat = get_latency()
    draw.text((10, 8), "DNS RESPONSE TIME", fill=FG, font=font_mid)
    draw.text((WIDTH - 10, 10), f"{get_hostname()} · {datetime.now():%H:%M}", fill=DIM, font=font_small, anchor="ra")
    if not lat:
        draw.text((WIDTH // 2, HEIGHT // 2), "No answered queries yet today", fill=DIM, font=font, anchor="mm")
        return img

    # three summary cards
    for i, (label, v) in enumerate((("AVERAGE", lat["avg"]), ("MEDIAN", lat["median"]), ("SLOWEST 5%", lat["p95"]))):
        x0 = 10 + i * 156
        panel(draw, (x0, 34, x0 + 148, 98), PANEL)
        draw.rectangle((x0, 34, x0 + 3, 98), fill=speed_color(v))
        draw.text((x0 + 14, 42), label, fill=DIM, font=font_tiny)
        draw.text((x0 + 14, 88), fmt(v), fill=speed_color(v), font=font_big, anchor="ls")

    # histogram (left)
    panel(draw, (10, 106, 226, 310), PANEL)
    draw.text((20, 114), f"{lat['n']:,} ANSWERS TODAY · MS", fill=DIM, font=font_tiny)
    top = max(lat["hist"]) or 1
    y = 134
    for (edge, label), n in zip(BUCKETS, lat["hist"]):
        draw.text((58, y + 7), label, fill=DIM, font=font_tiny, anchor="rm")
        w = 150 * n / top
        col = speed_color(edge - 0.001 if edge != float("inf") else 1000)
        draw.rectangle((64, y + 2, 64 + max(1, w), y + 12), fill=col if n else GRID)
        draw.text((216, y + 7), f"{n / lat['n'] * 100:.0f}%", fill=FG, font=font_tiny, anchor="rm")
        y += 21

    # hourly average (right)
    x0, y0, x1, y1 = 234, 106, WIDTH - 10, 310
    panel(draw, (x0, y0, x1, y1), PANEL)
    draw.text((x0 + 10, y0 + 8), "AVERAGE PER HOUR · 24 H", fill=DIM, font=font_tiny)
    gx0, gy0, gx1, gy1 = x0 + 34, y0 + 28, x1 - 10, y1 - 22
    vals = [v for v in lat["hourly"] if v is not None]
    vmax = max(vals) * 1.15 if vals else 1
    for k in range(4):
        gy = gy1 - (gy1 - gy0) * k / 3
        draw.line((gx0, gy, gx1, gy), fill=GRID)
        draw.text((gx0 - 4, gy), f"{vmax * k / 3:.0f}", fill=DIM, font=font_tiny, anchor="rm")
    pts = [(gx0 + (gx1 - gx0) * i / 23, gy1 - (gy1 - gy0) * v / vmax)
           for i, v in enumerate(lat["hourly"]) if v is not None]
    if len(pts) > 1:
        draw.polygon(pts + [(pts[-1][0], gy1), (pts[0][0], gy1)], fill=(18, 52, 60))
        draw.line(pts, fill=CYAN, width=2, joint="curve")
    for i, label in ((0, "-24h"), (12, "-12h"), (23, "now")):
        draw.text((gx0 + (gx1 - gx0) * i / 23, gy1 + 12), label, fill=DIM, font=font_tiny, anchor="mm")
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
