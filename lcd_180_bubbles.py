#!/usr/bin/env python3
"""Pi-hole LCD (480x320): today's busiest domains as packed bubbles sized by queries, blocked ones in red."""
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
TOP_N = 16

def get_domains():
    """[(domain, queries, blocked?)] for today's busiest domains."""
    try:
        return [(d, n, bool(b)) for d, n, b in query(
            f"SELECT domain, COUNT(*), MAX(CASE WHEN {BLOCKED} THEN 1 ELSE 0 END) FROM queries"
            f" WHERE timestamp >= {TODAY} GROUP BY domain ORDER BY 2 DESC LIMIT {TOP_N}")]
    except Exception as e:
        print(e); return []

get_domains = _every(STATS_TTL, get_domains)

# --- LAYOUT ---
AREA = (6, 30, 318, 314)       # where the bubbles go
FILL = 0.52                    # share of that area the bubbles cover
PAD = 3

def pack(sizes):
    """Centres for circles of the given radii (largest first): each one goes at the
    first free spot on a spiral out from the middle."""
    x0, y0, x1, y1 = AREA
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    placed = []
    for r in sizes:
        spot = None
        d = 0.0
        while spot is None and d < 400:
            for k in range(36):
                a = k * math.pi / 18 + d * 0.05
                cx, cy = mx + math.cos(a) * d * 1.15, my + math.sin(a) * d   # slightly wide spiral
                if not (x0 + r <= cx <= x1 - r and y0 + r <= cy <= y1 - r):
                    continue
                if all(math.hypot(cx - px, cy - py) >= r + pr + PAD for px, py, pr in placed):
                    spot = (cx, cy); break
            d += 2
        if spot is None:
            break                  # out of room: the rest are left off
        placed.append((*spot, r))
    return placed

# --- DRAW ---
BG    = (10, 12, 17)
PANEL = (23, 27, 35)
FG    = (236, 238, 242)
DIM   = (130, 138, 150)
BLUE  = (30, 104, 170)
RED   = (190, 52, 50)
font_tiny, font_small, font, font_mid, font_big = F(10), F(12), F(14), F(18), F(28)
FONTS = [(F(s), s) for s in (16, 14, 12, 11, 10)]

def short(domain):
    for p in ("www.", "api.", "cdn."):
        if domain.startswith(p) and domain.count(".") > 1:
            return domain[len(p):]
    return domain

def draw_screen(stats):
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img, "RGBA")
    doms = get_domains()
    draw.text((10, 8), "BUSIEST DOMAINS TODAY", fill=FG, font=font_mid)
    if doms:
        x0, y0, x1, y1 = AREA
        total = sum(n for _, n, _ in doms)
        k = math.sqrt((x1 - x0) * (y1 - y0) * FILL / (math.pi * total))
        circles = pack([max(6.0, k * math.sqrt(n)) for _, n, _ in doms])
        for (cx, cy, r), (d, n, blk) in zip(circles, doms):
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=RED if blk else BLUE)
            if r < 16:
                continue
            name = short(d)
            for f, size in FONTS:               # biggest font the name fits in
                if text_w(draw, name, f) <= 2 * r - 8 or size == 10:
                    break
            name = fit(draw, name, f, 2 * r - 8)
            if r >= 26:
                draw.text((cx, cy - 2), name, fill=FG, font=f, anchor="ms")
                draw.text((cx, cy + 3), f"{n:,}", fill=(255, 255, 255, 180), font=font_tiny, anchor="mt")
            else:
                draw.text((cx, cy), name, fill=FG, font=font_tiny, anchor="mm")
    else:
        draw.text((162, 170), "No queries yet today", fill=DIM, font=font, anchor="mm")

    # side panel
    s = stats or {"total": 0, "blocked": 0, "blocked_pct": 0.0, "clients": 0}
    px0, px1 = 328, WIDTH - 10
    panel(draw, (px0, 34, px1, HEIGHT - 10), PANEL)
    rows = [("QUERIES", f"{s['total']:,}", FG), ("BLOCKED", f"{s['blocked']:,}", (239, 83, 80)),
            ("BLOCKED %", f"{s['blocked_pct']:.1f}%", (239, 83, 80)), ("DEVICES", f"{s['clients']}", FG)]
    y = 46
    for label, value, col in rows:
        draw.text((px0 + 12, y), label, fill=DIM, font=font_tiny)
        draw.text((px0 + 12, y + 13), value, fill=col, font=font_mid)
        y += 46
    y += 4
    for col, label in ((BLUE, "allowed"), (RED, "blocked")):
        draw.ellipse((px0 + 12, y, px0 + 24, y + 12), fill=col)
        draw.text((px0 + 30, y + 6), label, fill=DIM, font=font_small, anchor="lm")
        y += 18
    draw.text((px0 + 12, y + 2), "size = queries today", fill=DIM, font=font_tiny)
    draw.text((px0 + 12, HEIGHT - 22), datetime.now().strftime("%a %H:%M"), fill=FG, font=font, anchor="ls")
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
