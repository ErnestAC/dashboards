#!/usr/bin/env python3
"""Pi-hole LCD (480x320): twin analog VU meters. Queries per minute and the blocked share, on needles."""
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
def get_rates():
    """Queries per minute over the last 5 minutes, the blocked share of them, and the busiest
    minute of the last 24 hours (sets the meter's full scale)."""
    now = int(time.time())
    try:
        (n, b), = query(f"SELECT COUNT(*), SUM(CASE WHEN {BLOCKED} THEN 1 ELSE 0 END) FROM queries"
                        " WHERE timestamp >= ?", (now - 300,))
        (peak,), = query("SELECT MAX(c) FROM (SELECT COUNT(*) AS c FROM queries WHERE timestamp >= ?"
                         " GROUP BY timestamp / 60)", (now - 86400,))
        return {"qpm": (n or 0) / 5, "blocked_pct": (b or 0) / n * 100 if n else 0.0, "peak": peak or 0}
    except Exception as e:
        print(e); return None

get_rates = _every(STATS_TTL, get_rates)

def nice_ceiling(v):
    """Smallest of 10, 20, 50, 100, 200, ... that is at least v."""
    m = 10
    while True:
        for k in (1, 2, 5):
            if m * k >= v:
                return m * k
        m *= 10

# --- DRAW ---
CASE   = (36, 28, 22)
BEZEL  = (18, 14, 11)
FACE   = (238, 226, 190)
INK    = (40, 34, 28)
REDINK = (196, 40, 32)
NEEDLE = (25, 22, 20)
BRASS  = (190, 150, 80)
FG     = (240, 230, 210)
DIM    = (168, 150, 120)
font_tiny, font_small, font, font_mid, font_big = F(10), F(12), F(14), F(18), F(24)

SWEEP = 90                # degrees from end to end of the scale

def meter(draw, box, value, full, red_from, ticks, label, unit):
    x0, y0, x1, y1 = box
    draw.rectangle((x0 - 4, y0 - 4, x1 + 4, y1 + 4), fill=BEZEL)
    draw.rectangle(box, fill=FACE)
    cx, cy = (x0 + x1) / 2, y1 + 10               # pivot sits just below the window
    r = cy - y0 - 30
    def at(v, rr):
        a = math.radians(-SWEEP / 2 + SWEEP * max(0.0, min(1.0, v / full)))
        return cx + math.sin(a) * rr, cy - math.cos(a) * rr
    # scale arc: black, then red from red_from
    steps = 60
    for i in range(steps):
        v0, v1 = full * i / steps, full * (i + 1) / steps
        draw.line((*at(v0, r), *at(v1, r)), fill=REDINK if v0 >= red_from else INK, width=2)
    if red_from < full:          # thick red band like a real VU
        for i in range(steps):
            v0, v1 = full * i / steps, full * (i + 1) / steps
            if v0 >= red_from:
                draw.line((*at(v0, r + 4), *at(v1, r + 4)), fill=REDINK, width=5)
    for v in ticks:
        draw.line((*at(v, r - 8), *at(v, r + 2)), fill=REDINK if v >= red_from else INK, width=2)
        draw.text(at(v, r + 16), f"{v:g}", fill=REDINK if v >= red_from else INK, font=font_tiny, anchor="mm")
    for i in range(len(ticks) - 1):                 # minor ticks halfway
        v = (ticks[i] + ticks[i + 1]) / 2
        draw.line((*at(v, r - 5), *at(v, r)), fill=INK, width=1)
    draw.text((cx, y1 - 40), label, fill=INK, font=font_mid, anchor="ms")
    draw.text((cx, y1 - 26), unit, fill=INK, font=font_tiny, anchor="ms")
    # needle, clipped to the window by drawing it from where it enters
    tip = at(value, r + 6)
    base = at(value, cy - y1 + 2)
    draw.line((*base, *tip), fill=NEEDLE, width=2)
    draw.rectangle((x0, y1 - 6, x1, y1), fill=(214, 200, 160))
    draw.pieslice((cx - 16, y1 - 10, cx + 16, y1 + 22), 180, 360, fill=CASE)

def draw_screen(stats):
    img = Image.new("RGB", (WIDTH, HEIGHT), CASE)
    draw = ImageDraw.Draw(img)
    rates = get_rates() or {"qpm": 0.0, "blocked_pct": 0.0, "peak": 0}
    full = nice_ceiling(max(10, rates["peak"]))
    step = full / 5
    meter(draw, (16, 36, 232, 180), rates["qpm"], full, full * 0.8,
          [step * i for i in range(6)], "QUERIES", "per minute · last 5 min")
    meter(draw, (248, 36, 464, 180), rates["blocked_pct"], 50, 40, [0, 10, 20, 30, 40, 50], "BLOCKED", "% · last 5 min")

    # name plate
    draw.text((WIDTH / 2, 18), f"{get_hostname().upper()}  ·  DNS LEVEL METERS", fill=BRASS, font=font_small, anchor="mm")
    # readouts
    s = stats or {"total": 0, "blocked": 0, "blocked_pct": 0.0, "clients": 0}
    cols = [("NOW", f"{rates['qpm']:.0f}/min"), ("PEAK 24 H", f"{rates['peak']}/min"),
            ("TODAY", f"{s['total']:,}"), ("BLOCKED", f"{s['blocked_pct']:.1f}%"),
            ("TIME", datetime.now().strftime("%H:%M"))]
    w = (WIDTH - 32) / len(cols)
    for i, (label, value) in enumerate(cols):
        cx = 16 + w * i + w / 2
        draw.text((cx, 212), label, fill=DIM, font=font_tiny, anchor="mm")
        draw.text((cx, 236), value, fill=FG, font=font_mid, anchor="mm")
    for i in range(1, len(cols)):
        x = 16 + w * i
        draw.line((x, 204, x, 248), fill=(60, 48, 38))
    draw.text((WIDTH / 2, 290), f"{get_ip()}  ·  {get_temp():.0f}°C  ·  up {get_uptime_short()}",
              fill=DIM, font=font_small, anchor="mm")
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
