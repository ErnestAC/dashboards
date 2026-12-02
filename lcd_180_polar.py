#!/usr/bin/env python3
"""Pi-hole LCD (480x320): the last 24 hours as a 24-hour clock face, one wedge per hour, blocked part inside."""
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
def get_by_hour():
    """{hour of day: (queries, blocked)} for the last 24 hours."""
    out = {h: (0, 0) for h in range(24)}
    try:
        for h, n, b in query(f"SELECT CAST(strftime('%H', timestamp, 'unixepoch', 'localtime') AS INTEGER),"
                             f" COUNT(*), SUM(CASE WHEN {BLOCKED} THEN 1 ELSE 0 END) FROM queries"
                             f" WHERE timestamp >= ? GROUP BY 1", (int(time.time()) - 86400,)):
            out[h] = (n, b or 0)
    except Exception as e:
        print(e)
    return out

get_by_hour = _every(STATS_TTL, get_by_hour)

# --- DRAW ---
BG    = (9, 11, 16)
PANEL = (23, 27, 35)
RING  = (30, 35, 46)
FG    = (230, 232, 236)
DIM   = (130, 138, 150)
RED   = (239, 83, 80)
BLUE  = (66, 165, 245)
NOW   = (144, 202, 249)
font_tiny, font_small, font, font_mid, font_big = F(10), F(12), F(14), F(18), F(30)

CX, CY, R_IN, R_MAX = 158, 164, 54, 130

def wedge(draw, a0, a1, r0, r1, fill):
    """Ring segment between angles a0..a1 (degrees, 0 = up, clockwise) and radii r0..r1."""
    if r1 <= r0: return
    steps = max(2, int(abs(a1 - a0) / 2))
    def pt(a, r):
        t = math.radians(a)
        return (CX + math.sin(t) * r, CY - math.cos(t) * r)
    outer = [pt(a0 + (a1 - a0) * i / steps, r1) for i in range(steps + 1)]
    inner = [pt(a1 - (a1 - a0) * i / steps, r0) for i in range(steps + 1)]
    draw.polygon(outer + inner, fill=fill)

def draw_screen(stats):
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)
    hours = get_by_hour()
    now = datetime.now()
    top = max(n for n, _ in hours.values()) or 1

    # dial: faint guide rings, then one wedge per hour of the day (midnight at the top)
    for r in (R_IN + (R_MAX - R_IN) * k / 3 for k in (1, 2, 3)):
        draw.ellipse((CX - r, CY - r, CX + r, CY + r), outline=RING, width=1)
    for h in range(24):
        n, b = hours[h]
        a0, a1 = h * 15 + 1.2, (h + 1) * 15 - 1.2
        r_all = R_IN + (R_MAX - R_IN) * n / top
        r_blk = R_IN + (R_MAX - R_IN) * b / top
        wedge(draw, a0, a1, R_IN, R_IN + 2, RING)
        wedge(draw, a0, a1, r_blk, r_all, NOW if h == now.hour else BLUE)
        wedge(draw, a0, a1, R_IN, r_blk, RED)
    for h, label in ((0, "00"), (6, "06"), (12, "12"), (18, "18")):
        t = math.radians(h * 15)
        draw.text((CX + math.sin(t) * (R_MAX + 12), CY - math.cos(t) * (R_MAX + 12)), label,
                  fill=DIM, font=font_tiny, anchor="mm")
    # hand pointing at the current time
    t = math.radians((now.hour + now.minute / 60) * 15)
    draw.line((CX + math.sin(t) * (R_IN - 8), CY - math.cos(t) * (R_IN - 8),
               CX + math.sin(t) * (R_MAX + 2), CY - math.cos(t) * (R_MAX + 2)), fill=FG, width=1)
    draw.text((CX, CY - 4), now.strftime("%H:%M"), fill=FG, font=font_big, anchor="ms")
    draw.text((CX, CY + 14), "LAST 24 H", fill=DIM, font=font_tiny, anchor="ms")

    # side panel
    x0, x1 = 322, WIDTH - 10
    draw.text((x0, 12), get_hostname(), fill=FG, font=font_mid)
    draw.text((x0, 34), now.strftime("%a %d %b"), fill=DIM, font=font_small)
    rows = [("QUERIES TODAY", f"{stats['total']:,}" if stats else "—", FG),
            ("BLOCKED", f"{stats['blocked']:,}" if stats else "—", RED),
            ("BLOCKED %", f"{stats['blocked_pct']:.1f}%" if stats else "—", RED),
            ("BUSIEST HOUR", "%02d:00" % max(hours, key=lambda h: hours[h][0]), BLUE)]
    y = 60
    for label, value, col in rows:
        panel(draw, (x0, y, x1, y + 46), PANEL)
        draw.text((x0 + 10, y + 7), label, fill=DIM, font=font_tiny)
        draw.text((x0 + 10, y + 20), value, fill=col, font=font_mid)
        y += 52
    draw.rectangle((x0, y + 6, x0 + 9, y + 15), fill=BLUE)
    draw.text((x0 + 14, y + 5), "allowed", fill=DIM, font=font_small)
    draw.rectangle((x0 + 74, y + 6, x0 + 83, y + 15), fill=RED)
    draw.text((x0 + 88, y + 5), "blocked", fill=DIM, font=font_small)
    draw.text((x0, HEIGHT - 20), fit(draw, f"{get_ip()}  up {get_uptime_short()}", font_small, x1 - x0),
              fill=DIM, font=font_small)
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
