#!/usr/bin/env python3
"""Pi-hole LCD (480x320): small multiples. Your six busiest devices, each with its own 24-hour chart."""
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
def get_devices():
    """[(name, [(queries, blocked)] x 24 hours, total, blocked)] for the six busiest devices of the last 24 h."""
    now = int(time.time()); start = now - now % 3600 - 23 * 3600
    try:
        top = query("SELECT client, COUNT(*) FROM queries WHERE timestamp >= ? GROUP BY client"
                    " ORDER BY 2 DESC LIMIT 6", (start,))
        if not top:
            return []
        ips = [ip for ip, _ in top]
        hours = {ip: [(0, 0)] * 24 for ip in ips}
        marks = ",".join("?" * len(ips))
        for ip, h, n, b in query(f"SELECT client, (timestamp - ?) / 3600, COUNT(*),"
                                 f" SUM(CASE WHEN {BLOCKED} THEN 1 ELSE 0 END) FROM queries"
                                 f" WHERE timestamp >= ? AND client IN ({marks}) GROUP BY 1, 2",
                                 (start, start, *ips)):
            if 0 <= h < 24:
                hours[ip][h] = (n, b or 0)
        names = client_names()
        return [(names.get(ip, ip), hours[ip], sum(n for n, _ in hours[ip]), sum(b for _, b in hours[ip]))
                for ip in ips]
    except Exception as e:
        print(e); return []

get_devices = _every(STATS_TTL, get_devices)

# --- DRAW ---
BG    = (11, 13, 18)
PANEL = (23, 27, 35)
BASE  = (40, 46, 58)
FG    = (230, 232, 236)
DIM   = (130, 138, 150)
COLS  = [(66, 165, 245), (102, 187, 106), (255, 183, 77), (171, 71, 188), (38, 198, 218), (240, 98, 146)]
RED   = (239, 83, 80)
font_tiny, font_small, font, font_mid = F(10), F(12), F(14), F(16)
SHARED_SCALE = False      # True: every chart uses the busiest device's scale

def draw_screen(stats):
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)
    devs = get_devices()
    draw.text((10, 8), "DEVICES · LAST 24 HOURS", fill=FG, font=font_mid)
    draw.text((WIDTH - 10, 11), datetime.now().strftime("%H:%M"), fill=DIM, font=font_small, anchor="ra")
    if not devs:
        draw.text((WIDTH // 2, HEIGHT // 2), "No queries in the last 24 hours", fill=DIM, font=font, anchor="mm")
        return img
    peak_all = max(max(n for n, _ in h) for _, h, _, _ in devs) or 1
    W2, H3 = (WIDTH - 30) / 2, (HEIGHT - 34 - 20 - 20) / 3
    for i, (name, hours, total, blocked) in enumerate(devs):
        col = COLS[i % len(COLS)]
        x0 = 10 + (i % 2) * (W2 + 10); y0 = 34 + (i // 2) * (H3 + 10)
        x1, y1 = x0 + W2, y0 + H3
        panel(draw, (x0, y0, x1, y1), PANEL)
        draw.rectangle((x0, y0 + 8, x0 + 3, y0 + 22), fill=col)
        draw.text((x0 + 10, y0 + 6), fit(draw, name, font, W2 - 110), fill=FG, font=font)
        draw.text((x1 - 10, y0 + 7), f"{total:,}", fill=FG, font=font_small, anchor="ra")
        pct = blocked / total * 100 if total else 0
        draw.text((x1 - 10, y0 + 22), f"{pct:.0f}% blocked", fill=RED if pct >= 25 else DIM, font=font_tiny, anchor="ra")
        # chart
        gx0, gy0, gx1, gy1 = x0 + 10, y0 + 30, x1 - 10, y1 - 8
        peak = peak_all if SHARED_SCALE else (max(n for n, _ in hours) or 1)
        bw = (gx1 - gx0) / 24
        draw.line((gx0, gy1, gx1, gy1), fill=BASE)
        for h, (n, b) in enumerate(hours):
            if not n:
                continue
            bx0, bx1 = gx0 + h * bw + 1, gx0 + (h + 1) * bw - 1
            top = gy1 - (gy1 - gy0) * n / peak
            draw.rectangle((bx0, top, bx1, gy1), fill=col)
            if b:
                draw.rectangle((bx0, top, bx1, top + (gy1 - gy0) * b / peak), fill=RED)
    draw.text((10, HEIGHT - 8), "each chart: queries per hour, blocked part in red, oldest on the left",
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
