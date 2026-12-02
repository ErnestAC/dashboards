#!/usr/bin/env python3
"""Pi-hole LCD (480x320): stacked areas. Queries per hour over 24 hours, one coloured band per device."""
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
TOP_N = 5

def get_bands():
    """[(name, [queries per hour] x 24)] for the busiest devices of the last 24 h, then 'others'."""
    now = int(time.time()); start = now - now % 3600 - 23 * 3600
    try:
        rows = query("SELECT client, (timestamp - ?) / 3600, COUNT(*) FROM queries WHERE timestamp >= ?"
                     " GROUP BY 1, 2", (start, start))
    except Exception as e:
        print(e); return []
    per = {}
    for ip, h, n in rows:
        if 0 <= h < 24:
            per.setdefault(ip, [0] * 24)[h] += n
    ranked = sorted(per, key=lambda ip: -sum(per[ip]))
    names = client_names()
    bands = [(names.get(ip, ip), per[ip]) for ip in ranked[:TOP_N]]
    rest = ranked[TOP_N:]
    if rest:
        bands.append((f"{len(rest)} others", [sum(per[ip][h] for ip in rest) for h in range(24)]))
    return bands

get_bands = _every(STATS_TTL, get_bands)

# --- DRAW ---
BG    = (11, 13, 18)
PANEL = (23, 27, 35)
GRID  = (36, 42, 54)
FG    = (230, 232, 236)
DIM   = (130, 138, 150)
COLS  = [(66, 165, 245), (102, 187, 106), (255, 183, 77), (171, 71, 188), (38, 198, 218), (96, 104, 120)]
font_tiny, font_small, font, font_mid = F(10), F(12), F(14), F(16)

def smooth(pts, steps=6):
    """Points along a gentle curve through pts (Catmull-Rom), so the bands don't look jagged."""
    out = []
    for i in range(len(pts) - 1):
        p0, p1, p2, p3 = pts[max(0, i - 1)], pts[i], pts[i + 1], pts[min(len(pts) - 1, i + 2)]
        for k in range(steps):
            t = k / steps
            out.append(tuple(0.5 * (2 * p1[j] + (p2[j] - p0[j]) * t
                                    + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t * t
                                    + (3 * p1[j] - p0[j] - 3 * p2[j] + p3[j]) * t ** 3) for j in (0, 1)))
    out.append(pts[-1])
    return out

def draw_screen(stats):
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)
    bands = get_bands()
    draw.text((10, 8), "WHO'S ASKING · LAST 24 HOURS", fill=FG, font=font_mid)
    if not bands:
        draw.text((WIDTH // 2, HEIGHT // 2), "No queries in the last 24 hours", fill=DIM, font=font, anchor="mm")
        return img
    gx0, gy0, gx1, gy1 = 40, 40, 330, 290
    totals = [sum(b[1][h] for b in bands) for h in range(24)]
    top = max(totals) * 1.08 or 1
    for k in range(5):
        gy = gy1 - (gy1 - gy0) * k / 4
        draw.line((gx0, gy, gx1, gy), fill=GRID)
        v = top * k / 4
        draw.text((gx0 - 6, gy), f"{v / 1000:.1f}k" if top >= 2000 else f"{v:.0f}", fill=DIM, font=font_tiny, anchor="rm")
    px = lambda h: gx0 + (gx1 - gx0) * h / 23
    py = lambda v: gy1 - (gy1 - gy0) * v / top
    below = [0] * 24
    for i, (name, vals) in enumerate(bands):
        above = [below[h] + vals[h] for h in range(24)]
        upper = smooth([(px(h), py(above[h])) for h in range(24)])
        lower = smooth([(px(h), py(below[h])) for h in range(24)])
        # clamp the curves so smoothing never dips a band below the one under it
        upper = [(x, min(y, ly)) for (x, y), (_, ly) in zip(upper, lower)]
        draw.polygon(upper + lower[::-1], fill=COLS[i % len(COLS)])
        below = above
    for h, label in ((0, "-24h"), (12, "-12h"), (23, "now")):
        draw.text((px(h), gy1 + 12), label, fill=DIM, font=font_tiny, anchor="mm")

    # legend, busiest first
    x0, x1, y = 344, WIDTH - 10, 40
    for i, (name, vals) in enumerate(bands):
        panel(draw, (x0, y, x1, y + 36), PANEL)
        draw.rectangle((x0, y, x0 + 4, y + 36), fill=COLS[i % len(COLS)])
        draw.text((x0 + 12, y + 5), fit(draw, name, font_small, x1 - x0 - 20), fill=FG, font=font_small)
        draw.text((x0 + 12, y + 20), f"{sum(vals):,} queries", fill=DIM, font=font_tiny)
        y += 42
    draw.text((x1, HEIGHT - 10), datetime.now().strftime("%H:%M"), fill=DIM, font=font_small, anchor="rs")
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
