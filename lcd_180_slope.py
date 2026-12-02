#!/usr/bin/env python3
"""Pi-hole LCD (480x320): slope chart. Today's most-blocked domains against yesterday's ranking: who climbed, who fell."""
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
TOP_N = 8

def midnight():
    """Local midnight today, as a Unix timestamp."""
    return int(time.mktime(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timetuple()))

def get_ranks():
    """(yesterday, today): each [(domain, blocked count)] best first."""
    start = midnight()
    sql = (f"SELECT domain, COUNT(*) FROM queries WHERE {BLOCKED} AND timestamp >= ? AND timestamp < ?"
           f" GROUP BY domain ORDER BY 2 DESC LIMIT {TOP_N}")
    try:
        return query(sql, (start - 86400, start)), query(sql, (start, start + 86400))
    except Exception as e:
        print(e); return [], []

get_ranks = _every(STATS_TTL, get_ranks)

# --- DRAW ---
BG    = (11, 13, 18)
FG    = (230, 232, 236)
DIM   = (130, 138, 150)
FAINT = (52, 58, 72)
UP    = (239, 83, 80)       # blocked more than yesterday
DOWN  = (102, 187, 106)     # blocked less
SAME  = (120, 128, 144)
NEW   = (255, 183, 77)
font_tiny, font_small, font, font_mid = F(10), F(12), F(13), F(16)

LX, RX = 168, 312           # the two rank columns
Y0, DY = 58, 30

def short(d):
    return d[4:] if d.startswith("www.") else d

def draw_screen(stats):
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)
    yday, today = get_ranks()
    draw.text((10, 8), "MOST BLOCKED: YESTERDAY VS TODAY", fill=FG, font=font_mid)
    draw.text((WIDTH - 10, 11), datetime.now().strftime("%H:%M"), fill=DIM, font=font_small, anchor="ra")
    draw.text((LX, 40), "YESTERDAY", fill=DIM, font=font_tiny, anchor="mm")
    draw.text((RX, 40), "TODAY", fill=DIM, font=font_tiny, anchor="mm")
    if not today and not yday:
        draw.text((WIDTH // 2, HEIGHT // 2), "Nothing blocked yet", fill=DIM, font=font, anchor="mm")
        return img
    yrank = {d: i for i, (d, _) in enumerate(yday)}
    trank = {d: i for i, (d, _) in enumerate(today)}
    ry = lambda i: Y0 + i * DY
    # lines first, then dots and labels on top
    for d, i in trank.items():
        if d in yrank:
            j = yrank[d]
            col = UP if i < j else DOWN if i > j else SAME
            draw.line((LX, ry(j), RX, ry(i)), fill=col, width=3 if i != j else 2)
    for d, j in yrank.items():
        if d not in trank:                       # dropped out of today's top list
            draw.line((LX, ry(j), LX + 36, ry(j) + 10), fill=FAINT, width=2)
    for i, (d, n) in enumerate(yday):
        col = SAME if d in trank else FAINT
        draw.ellipse((LX - 5, ry(i) - 5, LX + 5, ry(i) + 5), fill=col)
        draw.text((LX - 12, ry(i)), fit(draw, short(d), font, LX - 60), fill=FG if d in trank else DIM,
                  font=font, anchor="rm")
        draw.text((12, ry(i)), f"{n:,}", fill=DIM, font=font_tiny, anchor="lm")
    for i, (d, n) in enumerate(today):
        j = yrank.get(d)
        col = NEW if j is None else UP if i < j else DOWN if i > j else SAME
        draw.ellipse((RX - 5, ry(i) - 5, RX + 5, ry(i) + 5), fill=col)
        mark = "new" if j is None else f"{j - i}" if i < j else f"{i - j}" if i > j else "="
        draw.text((RX + 12, ry(i)), fit(draw, short(d), font, WIDTH - RX - 70), fill=FG, font=font, anchor="lm")
        draw.text((WIDTH - 10, ry(i) - 6), f"{n:,}", fill=DIM, font=font_tiny, anchor="rm")
        draw.text((WIDTH - 10, ry(i) + 6), mark, fill=col, font=font_tiny, anchor="rm")
        if j is not None and i != j:          # small up or down triangle before the number of places
            tx, ty = WIDTH - 16 - text_w(draw, mark, font_tiny), ry(i) + 6
            pts = [(tx - 6, ty + 3), (tx, ty + 3), (tx - 3, ty - 3)] if i < j else [(tx - 6, ty - 3), (tx, ty - 3), (tx - 3, ty + 3)]
            draw.polygon(pts, fill=col)
    # legend
    y = HEIGHT - 12
    x = 12
    for col, label in ((UP, "climbed"), (DOWN, "fell"), (SAME, "same place"), (NEW, "new in top"),
                       (FAINT, "dropped out")):
        draw.ellipse((x, y - 9, x + 8, y - 1), fill=col)
        draw.text((x + 12, y), label, fill=DIM, font=font_tiny, anchor="ls")
        x += text_w(draw, label, font_tiny) + 30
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
