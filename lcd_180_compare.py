#!/usr/bin/env python3
"""Pi-hole LCD (480x320): today against yesterday. Running query totals hour by hour, and how far ahead or behind today is."""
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

def get_days():
    """Per-hour (queries, blocked) for yesterday and today: {"yesterday": [24], "today": [24]}."""
    start = midnight() - 86400
    hours = [(0, 0)] * 48
    try:
        for h, n, b in query(f"SELECT (timestamp - ?) / 3600, COUNT(*), SUM(CASE WHEN {BLOCKED} THEN 1 ELSE 0 END)"
                             " FROM queries WHERE timestamp >= ? GROUP BY 1", (start, start)):
            if 0 <= h < 48:
                hours[h] = (n, b or 0)
    except Exception as e:
        print(e)
    return {"yesterday": hours[:24], "today": hours[24:]}

get_days = _every(STATS_TTL, get_days)

# --- DRAW ---
BG    = (11, 13, 18)
PANEL = (23, 27, 35)
GRID  = (36, 42, 54)
FG    = (230, 232, 236)
DIM   = (130, 138, 150)
GHOST = (96, 104, 120)
BLUE  = (66, 165, 245)
RED   = (239, 83, 80)
GREEN = (102, 187, 106)
font_tiny, font_small, font, font_mid, font_big = F(10), F(12), F(14), F(18), F(30)

def running(hours):
    out, t = [], 0
    for n, _ in hours:
        t += n; out.append(t)
    return out

def delta_text(now, then):
    if not then:
        return "—", DIM
    d = (now - then) / then * 100
    return f"{d:+.0f}%", GREEN if d <= 0 else RED if d > 15 else FG

def draw_screen(stats):
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)
    days = get_days()
    now = datetime.now()
    h_now = now.hour
    frac = now.minute / 60
    y_run, t_run = running(days["yesterday"]), running(days["today"])
    # yesterday up to the same time of day (current hour pro rata)
    y_same = (y_run[h_now - 1] if h_now else 0) + days["yesterday"][h_now][0] * frac
    t_total = t_run[h_now]
    y_blk = sum(b for _, b in days["yesterday"]); y_all = y_run[-1]
    t_blk = sum(b for _, b in days["today"][:h_now + 1])

    draw.text((10, 8), "TODAY VS YESTERDAY", fill=FG, font=font_mid)
    draw.text((WIDTH - 10, 11), f"{get_hostname()} · {now:%H:%M}", fill=DIM, font=font_small, anchor="ra")

    # cards
    dtxt, dcol = delta_text(t_total, y_same)
    cards = [("QUERIES SO FAR", f"{t_total:,}", FG, f"yesterday {y_same:,.0f}"),
             ("DIFFERENCE", dtxt, dcol, "busier" if t_total > y_same else "quieter"),
             ("BLOCKED", f"{t_blk / t_total * 100:.1f}%" if t_total else "—", RED,
              f"yesterday {y_blk / y_all * 100:.1f}%" if y_all else "yesterday —")]
    for i, (label, value, col, sub) in enumerate(cards):
        x0 = 10 + i * 156
        panel(draw, (x0, 34, x0 + 148, 104), PANEL)
        draw.text((x0 + 12, 42), label, fill=DIM, font=font_tiny)
        draw.text((x0 + 12, 84), value, fill=col, font=font_big, anchor="ls")
        draw.text((x0 + 12, 97), fit(draw, sub, font_tiny, 126), fill=DIM, font=font_tiny, anchor="ls")

    # running totals chart
    x0, y0, x1, y1 = 10, 112, WIDTH - 10, HEIGHT - 10
    panel(draw, (x0, y0, x1, y1), PANEL)
    gx0, gy0, gx1, gy1 = x0 + 44, y0 + 26, x1 - 14, y1 - 22
    top = max(y_run[-1], t_total, 1) * 1.08
    for k in range(5):
        gy = gy1 - (gy1 - gy0) * k / 4
        draw.line((gx0, gy, gx1, gy), fill=GRID)
        v = top * k / 4
        draw.text((gx0 - 6, gy), f"{v / 1000:.0f}k" if top >= 4000 else f"{v:.0f}", fill=DIM, font=font_tiny, anchor="rm")
    for h in (0, 6, 12, 18, 24):
        gx = gx0 + (gx1 - gx0) * h / 24
        draw.text((gx, gy1 + 11), f"{h % 24:02d}:00", fill=DIM, font=font_tiny, anchor="mm")
    px = lambda h: gx0 + (gx1 - gx0) * h / 24
    py = lambda v: gy1 - (gy1 - gy0) * v / top
    ypts = [(px(0), py(0))] + [(px(h + 1), py(v)) for h, v in enumerate(y_run)]
    draw.line(ypts, fill=GHOST, width=2, joint="curve")
    tpts = [(px(0), py(0))] + [(px(h + 1), py(v)) for h, v in enumerate(t_run[:h_now])]
    tpts.append((px(h_now + frac), py(t_total)))
    draw.polygon(tpts + [(tpts[-1][0], gy1), (gx0, gy1)], fill=(18, 40, 62))
    draw.line(tpts, fill=BLUE, width=3, joint="curve")
    ex, ey = tpts[-1]
    draw.ellipse((ex - 4, ey - 4, ex + 4, ey + 4), fill=BLUE)
    draw.line((ex, gy0, ex, gy1), fill=GRID)
    # legend
    lx = x0 + 12
    draw.line((lx, y0 + 14, lx + 16, y0 + 14), fill=BLUE, width=3)
    draw.text((lx + 22, y0 + 14), "today", fill=FG, font=font_small, anchor="lm")
    draw.line((lx + 74, y0 + 14, lx + 90, y0 + 14), fill=GHOST, width=2)
    draw.text((lx + 96, y0 + 14), f"yesterday ({y_all:,})", fill=DIM, font=font_small, anchor="lm")
    draw.text((x1 - 12, y0 + 14), "RUNNING TOTAL", fill=DIM, font=font_tiny, anchor="rm")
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
