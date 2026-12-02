#!/usr/bin/env python3
"""Pi-hole LCD (480x320): today's queries flowing from each device to allowed or blocked."""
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
TOP_N = 6

def get_flows():
    """[(device name, queries, blocked)] for today's busiest devices, the rest as 'others'."""
    try:
        rows = query(f"SELECT client, COUNT(*), SUM(CASE WHEN {BLOCKED} THEN 1 ELSE 0 END) FROM queries"
                     f" WHERE timestamp >= {TODAY} GROUP BY client ORDER BY 2 DESC")
    except Exception as e:
        print(e); return []
    names = client_names()
    out = [(names.get(ip, ip), n, b or 0) for ip, n, b in rows[:TOP_N]]
    rest = rows[TOP_N:]
    if rest:
        out.append((f"{len(rest)} others", sum(r[1] for r in rest), sum(r[2] or 0 for r in rest)))
    return out

get_flows = _every(STATS_TTL, get_flows)

# --- DRAW ---
BG    = (10, 11, 16)
FG    = (230, 232, 236)
DIM   = (130, 138, 150)
NODE  = (54, 62, 78)
BLUE  = (66, 165, 245)
RED   = (239, 83, 80)
font_tiny, font_small, font, font_mid = F(10), F(12), F(14), F(16)

TOP, BOTTOM, GAP = 34, HEIGHT - 26, 6
LX, LW = 132, 10          # device bars: x and width
RX, RW = 352, 12          # allowed / blocked bars

def ease(t):
    return t * t * (3 - 2 * t)

def band(draw, x0, a0, a1, x1, b0, b1, fill):
    """A smooth ribbon from the span a0..a1 at x0 to b0..b1 at x1."""
    steps = 24
    top = [(x0 + (x1 - x0) * i / steps, a0 + (b0 - a0) * ease(i / steps)) for i in range(steps + 1)]
    bot = [(x0 + (x1 - x0) * i / steps, a1 + (b1 - a1) * ease(i / steps)) for i in reversed(range(steps + 1))]
    draw.polygon(top + bot, fill=fill)

def draw_screen(stats):
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img, "RGBA")
    draw.text((10, 8), "WHERE TODAY'S QUERIES WENT", fill=FG, font=font_mid)
    draw.text((WIDTH - 10, 10), datetime.now().strftime("%H:%M"), fill=DIM, font=font_small, anchor="ra")
    flows = get_flows()
    total = sum(n for _, n, _ in flows)
    if not total:
        draw.text((WIDTH // 2, HEIGHT // 2), "No queries yet today", fill=DIM, font=font, anchor="mm")
        return img
    blocked = sum(b for _, _, b in flows)

    # left: one bar per device, stacked with gaps
    k = (BOTTOM - TOP - GAP * (len(flows) - 1)) / total
    # right: allowed on top, blocked below, one gap between
    kr = (BOTTOM - TOP - GAP * 3) / total
    ra_y, rb_y = TOP, TOP + (total - blocked) * kr + GAP * 3
    y = TOP
    for name, n, b in flows:
        h, ha, hb = n * k, (n - b) * k, b * k
        draw.rectangle((LX, y, LX + LW, y + h), fill=NODE)
        if h + GAP >= 14:                 # room for a name
            big = h >= 30                 # and for the count under it
            draw.text((LX - 8, y + h / 2 - (6 if big else 0)), fit(draw, name, font_small, LX - 18),
                      fill=FG, font=font_small, anchor="rm")
            if big:
                draw.text((LX - 8, y + h / 2 + 9), f"{n:,}", fill=DIM, font=font_tiny, anchor="rm")
        # allowed part leaves the top of the device bar, blocked part the bottom
        a_h, b_h = (n - b) * kr, b * kr
        band(draw, LX + LW, y, y + ha, RX, ra_y, ra_y + a_h, (66, 165, 245, 110))
        band(draw, LX + LW, y + ha, y + h, RX, rb_y, rb_y + b_h, (239, 83, 80, 150))
        ra_y += a_h; rb_y += b_h
        y += h + GAP

    a_top, a_bot = TOP, TOP + (total - blocked) * kr
    b_top, b_bot = a_bot + GAP * 3, BOTTOM
    draw.rectangle((RX, a_top, RX + RW, a_bot), fill=BLUE)
    draw.rectangle((RX, b_top, RX + RW, b_bot), fill=RED)
    for (t, b), label, n, col in (((a_top, a_bot), "ALLOWED", total - blocked, BLUE),
                                  ((b_top, b_bot), "BLOCKED", blocked, RED)):
        cy = (t + b) / 2
        draw.text((RX + RW + 8, cy - 9), label, fill=col, font=font_small, anchor="lm")
        draw.text((RX + RW + 8, cy + 7), f"{n:,}", fill=FG, font=font_mid, anchor="lm")
        draw.text((RX + RW + 8, cy + 23), f"{n / total * 100:.1f}%", fill=DIM, font=font_tiny, anchor="lm")
    draw.text((10, HEIGHT - 10), f"{total:,} queries from {stats['clients'] if stats else len(flows)} devices",
              fill=DIM, font=font_tiny, anchor="ls")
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
