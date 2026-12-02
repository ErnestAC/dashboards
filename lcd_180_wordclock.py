#!/usr/bin/env python3
"""Pi-hole LCD (480x320): word clock. The time spelled out in a grid of letters, to the nearest five minutes, with Pi-hole stats beside it."""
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

# --- WORDS ---
GRID = ["ITKISAHALFXT",
        "TENQUARTERZY",
        "TWENTYFIVEXW",
        "MINUTESXPAST",
        "TOXONETHREEL",
        "TWOFOURFIVEK",
        "SIXSEVENTENJ",
        "EIGHTNINEXQV",
        "ELEVENPIHOLE",
        "TWELVEOCLOCK"]
# word -> (row, first column, length)
WORDS = {
    "IT": (0, 0, 2), "IS": (0, 3, 2), "HALF": (0, 6, 4),
    "TEN_M": (1, 0, 3), "QUARTER": (1, 3, 7),
    "TWENTY": (2, 0, 6), "FIVE_M": (2, 6, 4),
    "MINUTES": (3, 0, 7), "PAST": (3, 8, 4),
    "TO": (4, 0, 2), "ONE": (4, 3, 3), "THREE": (4, 6, 5),
    "TWO": (5, 0, 3), "FOUR": (5, 3, 4), "FIVE": (5, 7, 4),
    "SIX": (6, 0, 3), "SEVEN": (6, 3, 5), "TEN": (6, 8, 3),
    "EIGHT": (7, 0, 5), "NINE": (7, 5, 4),
    "ELEVEN": (8, 0, 6), "PIHOLE": (8, 6, 6),
    "TWELVE": (9, 0, 6), "OCLOCK": (9, 6, 6),
}
HOURS = ["TWELVE", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE", "TEN", "ELEVEN"]
MINUTES = {0: ["OCLOCK"], 5: ["FIVE_M", "MINUTES", "PAST"], 10: ["TEN_M", "MINUTES", "PAST"],
           15: ["QUARTER", "PAST"], 20: ["TWENTY", "MINUTES", "PAST"],
           25: ["TWENTY", "FIVE_M", "MINUTES", "PAST"], 30: ["HALF", "PAST"],
           35: ["TWENTY", "FIVE_M", "MINUTES", "TO"], 40: ["TWENTY", "MINUTES", "TO"],
           45: ["QUARTER", "TO"], 50: ["TEN_M", "MINUTES", "TO"], 55: ["FIVE_M", "MINUTES", "TO"]}

def lit_words(now):
    m = now.minute - now.minute % 5
    hour = now.hour + (1 if m >= 35 else 0)
    return ["IT", "IS"] + MINUTES[m] + [HOURS[hour % 12]]

# --- DRAW ---
BG    = (8, 9, 12)
OFF   = (34, 37, 46)
ON    = (245, 246, 250)
ACCENT = (239, 83, 80)
PANEL = (22, 24, 31)
DIM   = (130, 136, 150)
FG    = (230, 232, 236)
font_tiny, font_small, font_mid, font_big, font_letter = F(10), F(12), F(18), F(26), F(18)
GX, GY, CW, CH = 14, 14, 26, 28

def draw_screen(stats):
    img = Image.new("RGB", (WIDTH, HEIGHT), BG)
    draw = ImageDraw.Draw(img)
    now = datetime.now()
    lit = set()
    for w in lit_words(now):
        r, c, n = WORDS[w]
        lit.update((r, c + k) for k in range(n))
    r, c, n = WORDS["PIHOLE"]
    pihole = {(r, c + k) for k in range(n)}
    for r, row in enumerate(GRID):
        for c, ch in enumerate(row):
            col = ON if (r, c) in lit else ACCENT if (r, c) in pihole else OFF
            draw.text((GX + c * CW + CW / 2, GY + r * CH + CH / 2), ch, fill=col, font=font_letter, anchor="mm")
    # one dot per minute past the last five
    for k in range(4):
        x = GX + CW * 6 - 30 + k * 20
        draw.ellipse((x - 3, 302, x + 3, 308), fill=ON if k < now.minute % 5 else OFF)

    # stats column
    s = stats or {"total": 0, "blocked": 0, "blocked_pct": 0.0, "clients": 0, "last_blocked": "—"}
    x0, x1 = 336, WIDTH - 10
    panel(draw, (x0, 14, x1, HEIGHT - 14), PANEL, r=10)
    rows = [("BLOCKED TODAY", f"{s['blocked_pct']:.1f}%", ACCENT), ("QUERIES", f"{s['total']:,}", FG),
            ("DEVICES", f"{s['clients']}", FG), ("PI", f"{get_temp():.0f}°C", FG)]
    y = 26
    for label, value, col in rows:
        draw.text((x0 + 12, y), label, fill=DIM, font=font_tiny)
        draw.text((x0 + 12, y + 13), value, fill=col, font=font_big if y == 26 else font_mid)
        y += 58 if y == 26 else 46
    draw.text((x0 + 12, y), "LAST BLOCKED", fill=DIM, font=font_tiny)
    draw.text((x0 + 12, y + 14), fit(draw, s["last_blocked"], font_small, x1 - x0 - 24), fill=FG, font=font_small)
    draw.text((x0 + 12, HEIGHT - 26), now.strftime("%H:%M · %a"), fill=DIM, font=font_small, anchor="ls")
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
