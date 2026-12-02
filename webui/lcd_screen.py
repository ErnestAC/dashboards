#!/usr/bin/env python3
"""Draw a user-made screen (a layout saved by the web UI's editor) on the LCD.

usage: lcd_screen.py <layout.json>

lcd_runner.py starts this for dashboards named "custom:<id>". The layout is data,
checked by screens.sanitize(); it is reloaded when the file changes, so saving in
the editor updates the screen within a couple of seconds. The drawing rules here
match the editor's (webui/editor.html), so the LCD shows what the editor showed.
"""
import math
import os
import re
import socket
import sqlite3
import sys
import time
from datetime import datetime

from PIL import Image, ImageChops, ImageDraw, ImageFont

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import screens  # noqa: E402

try:
    import psutil
except ImportError:
    psutil = None

FB_DEV = os.environ.get("LCD_FB_DEV", "/dev/fb1")
DB_PATH = "/etc/pihole/pihole-FTL.db"
UPDATE_INTERVAL = 2
STATS_TTL = 30
W, H = screens.WIDTH, screens.HEIGHT

# Every Pi-hole status that means "blocked" (gravity, regex, denylist, their CNAME
# variants, upstream-blocked, database busy, special domains)
BLOCKED = "status IN (1,4,5,6,7,8,9,10,11,15,16)"
TODAY = "strftime('%s','now','localtime','start of day','utc')"


# ------------------------------------------------------------------ data
def _every(seconds, fn):
    cache = {}
    def wrapper(*args):
        hit = cache.get(args)
        if hit is None or time.time() - hit[0] >= seconds:
            hit = cache[args] = (time.time(), fn(*args))
        return hit[1]
    return wrapper


def _query(sql, args=()):
    conn = sqlite3.connect(DB_PATH, timeout=5)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def get_stats():
    try:
        (total, blocked, clients, last), = _query(
            f"SELECT COUNT(*), SUM(CASE WHEN {BLOCKED} THEN 1 ELSE 0 END), COUNT(DISTINCT client),"
            f" (SELECT domain FROM queries WHERE {BLOCKED} ORDER BY timestamp DESC LIMIT 1)"
            f" FROM queries WHERE timestamp >= {TODAY}")
        return {"total": total or 0, "blocked": blocked or 0, "clients": clients or 0,
                "last_blocked": last or "—"}
    except Exception as e:
        print("stats:", e)
        return None


def get_hourly():
    """Last 24 hours, oldest first: [(total, blocked)]."""
    hours = [(0, 0)] * 24
    try:
        now = int(time.time())
        start = now - now % 3600 - 23 * 3600
        for h, n, b in _query(f"SELECT (timestamp - ?) / 3600, COUNT(*),"
                              f" SUM(CASE WHEN {BLOCKED} THEN 1 ELSE 0 END)"
                              f" FROM queries WHERE timestamp >= ? GROUP BY 1", (start, start)):
            if 0 <= h < 24:
                hours[h] = (n, b or 0)
    except Exception as e:
        print("hourly:", e)
    return hours


def get_list(source):
    """[(label, count or None)] for a list widget."""
    try:
        if source == "last_blocked":
            return [(d, None) for d, in _query(
                f"SELECT domain FROM queries WHERE {BLOCKED} AND timestamp >= strftime('%s','now','-1 day')"
                " GROUP BY domain ORDER BY MAX(timestamp) DESC LIMIT 12")]
        if source == "top_blocked":
            return _query(f"SELECT domain, COUNT(*) FROM queries WHERE {BLOCKED} AND timestamp >= {TODAY}"
                          " GROUP BY domain ORDER BY 2 DESC LIMIT 12")
        if source == "top_domains":
            return _query(f"SELECT domain, COUNT(*) FROM queries WHERE timestamp >= {TODAY}"
                          " GROUP BY domain ORDER BY 2 DESC LIMIT 12")
        if source == "top_clients":
            rows = _query(f"SELECT client, COUNT(*) FROM queries WHERE timestamp >= {TODAY}"
                          " GROUP BY client ORDER BY 2 DESC LIMIT 12")
            try:
                names = dict(_query("SELECT ip, name FROM client_by_id WHERE name IS NOT NULL AND name != ''"))
            except sqlite3.Error:
                names = {}
            return [(names.get(ip, ip), n) for ip, n in rows]
    except Exception as e:
        print("list:", e)
    return []


def get_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]; s.close(); return ip
    except OSError:
        return "N/A"


def get_temp():
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            return int(f.read()) / 1000
    except (OSError, ValueError):
        return 0.0


def get_uptime():
    try:
        with open("/proc/uptime") as f:
            t = int(float(f.read().split()[0]))
        d, h, m = t // 86400, (t // 3600) % 24, (t // 60) % 60
        return f"{d}d {h}h" if d else f"{h}h {m}m"
    except (OSError, ValueError):
        return "N/A"


# database answers change slowly: reuse them for STATS_TTL seconds
get_stats = _every(STATS_TTL, get_stats)
get_hourly = _every(STATS_TTL, get_hourly)
# Pi-hole statuses for an answer that came from upstream or from the cache
FORWARDED, CACHED = "status IN (2)", "status IN (3,14)"


def get_answers():
    """Today's queries by how they were answered: {blocked, forwarded, cached, other}."""
    try:
        (n, b, f, c), = _query(
            f"SELECT COUNT(*), SUM(CASE WHEN {BLOCKED} THEN 1 ELSE 0 END),"
            f" SUM(CASE WHEN {FORWARDED} THEN 1 ELSE 0 END), SUM(CASE WHEN {CACHED} THEN 1 ELSE 0 END)"
            f" FROM queries WHERE timestamp >= {TODAY}")
        b, f, c = b or 0, f or 0, c or 0
        return {"blocked": b, "forwarded": f, "cached": c, "other": max(0, (n or 0) - b - f - c)}
    except Exception as e:
        print("answers:", e)
        return {k: 0 for k in screens.ANSWERS}


get_list = _every(STATS_TTL, get_list)
get_answers = _every(STATS_TTL, get_answers)
get_ip = _every(300, get_ip)


def values():
    """(text values for {placeholders}, 0..100 values for bars and rings)."""
    now = datetime.now()
    st = get_stats()
    cpu = psutil.cpu_percent() if psutil else 0.0
    mem = psutil.virtual_memory().percent if psutil else 0.0
    disk = psutil.disk_usage("/").percent if psutil else 0.0
    temp = get_temp()
    pct = st["blocked"] / st["total"] * 100 if st and st["total"] else 0.0
    try:
        load = f"{os.getloadavg()[0]:.2f}"
    except OSError:
        load = "—"
    text = {
        "time": now.strftime("%H:%M"), "date": now.strftime("%a %d %b"), "day": now.strftime("%A"),
        "host": socket.gethostname(), "ip": get_ip(),
        "queries": f"{st['total']:,}" if st else "—",
        "blocked": f"{st['blocked']:,}" if st else "—",
        "allowed": f"{st['total'] - st['blocked']:,}" if st else "—",
        "blocked_pct": f"{pct:.1f}%" if st else "—",
        "allowed_pct": f"{100 - pct:.1f}%" if st and st["total"] else "—",
        "clients": f"{st['clients']}" if st else "—",
        "queries_hour": f"{get_hourly()[-1][0]:,}",
        "last_blocked": st["last_blocked"] if st else "—",
        "cpu": f"{cpu:.0f}%", "mem": f"{mem:.0f}%", "disk": f"{disk:.0f}%",
        "temp": f"{temp:.0f}°C", "uptime": get_uptime(), "load": load,
    }
    percent = {"blocked_pct": pct, "allowed_pct": 100 - pct if st and st["total"] else 0.0,
               "cpu": cpu, "mem": mem, "disk": disk,
               "temp": max(0.0, min(100.0, temp / 85 * 100))}
    return text, percent


# ---------------------------------------------------------------- drawing
# Keep these in step with the drawing functions in editor.html.
_fonts = {}


def font(face, size):
    key = (face, size)
    if key not in _fonts:
        path = screens.font_file(face)
        _fonts[key] = ImageFont.truetype(path, size) if path else ImageFont.load_default()
    return _fonts[key]


def rnd(v):
    return int(math.floor(v + 0.5))


def rgb(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def fit(s, f, maxw):
    if f.getlength(s) <= maxw:
        return s
    while s and f.getlength(s + "…") > maxw:
        s = s[:-1]
    return s + "…" if s else ""


def fill_text(template, vals):
    return re.sub(r"\{(\w+)\}", lambda m: vals.get(m[1], m[0]), template)


def rounded(draw, x, y, w, h, r, fill=None, outline=None, width=0):
    if w <= 0 or h <= 0:
        return
    r = max(0, min(r, w // 2, h // 2))
    box = (x, y, x + w - 1, y + h - 1)
    if hasattr(draw, "rounded_rectangle"):
        draw.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)
    else:
        draw.rectangle(box, fill=fill, outline=outline, width=width)


def series(hours, kind):
    """One number per hour for a line chart."""
    if kind == "blocked":
        return [b for _, b in hours]
    if kind == "allowed":
        return [n - b for n, b in hours]
    if kind == "pct":
        return [b / n * 100 if n else 0 for n, b in hours]
    return [n for n, _ in hours]


def dashes(x0, y0, x1, y1, dash):
    """The pieces of a line from (x0, y0) to (x1, y1): the whole line when dash is 0."""
    length = math.hypot(x1 - x0, y1 - y0)
    if not dash or length <= dash:
        return [(x0, y0, x1, y1)]
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    out, t = [], 0.0
    while t < length:
        e = min(t + dash, length)
        out.append((x0 + ux * t, y0 + uy * t, x0 + ux * e, y0 + uy * e))
        t += 2 * dash
    return out


def gauge_geometry(x, y, ww, hh, style):
    """(centre x, centre y, radius, start angle, sweep) for a gauge; angles in degrees,
    clockwise from 3 o'clock, as both PIL and the canvas measure them."""
    if style == "wide":                       # 270°, open at the bottom
        k = 1 + math.sqrt(0.5)                # height in radii
        r = min(ww / 2, hh / k)
        return x + ww / 2, y + (hh - r * k) / 2 + r, r, 135.0, 270.0
    r = min(ww / 2, hh)                       # 180°, flat side down
    return x + ww / 2, y + (hh - r) / 2 + r, r, 180.0, 180.0


def mix(c1, c2, t):
    """The colour t of the way from c1 to c2 (both "#rrggbb"), as an RGB tuple."""
    a, b = rgb(c1), rgb(c2)
    return tuple(rnd(a[i] + (b[i] - a[i]) * t) for i in range(3))


def cells(start, length, n, gap):
    """[(first, last)] pixel offsets of n equal cells with gaps, rounded like the editor."""
    size = (length - gap * (n - 1)) / n
    return [(rnd(i * (size + gap)), rnd(i * (size + gap) + size) - 1) for i in range(n)]


def draw_widget(draw, w, text_vals, pct_vals):
    x, y, ww, hh, t = w["x"], w["y"], w["w"], w["h"], w["type"]
    if t == "rect":
        ow = w["outline_w"]
        rounded(draw, x, y, ww, hh, w["radius"], fill=rgb(w["color"]),
                outline=rgb(w["outline"]) if ow else None, width=ow)
    elif t == "text":
        f = font(w["font"], w["size"])
        s = fit(fill_text(w["text"], text_vals), f, ww)
        ax, anchor = {"left": (x, "la"), "center": (x + ww / 2, "ma"), "right": (x + ww, "ra")}[w["align"]]
        draw.text((ax, y), s, fill=rgb(w["color"]), font=f, anchor=anchor)
    elif t == "bar":
        r = min(w["radius"], hh // 2)
        rounded(draw, x, y, ww, hh, r, fill=rgb(w["track"]))
        fw = rnd(ww * max(0.0, min(100.0, pct_vals[w["metric"]])) / 100)
        if fw > 0:
            rounded(draw, x, y, fw, hh, min(r, fw // 2), fill=rgb(w["color"]))
    elif t == "ring":
        side = min(ww, hh)
        bx, by = x + (ww - side) // 2, y + (hh - side) // 2
        th = max(1, min(w["thickness"], side // 2))
        box = (bx, by, bx + side - 1, by + side - 1)
        draw.ellipse(box, outline=rgb(w["track"]), width=th)
        sweep = 360 * max(0.0, min(100.0, pct_vals[w["metric"]])) / 100
        if sweep > 0:
            draw.arc(box, -90, -90 + sweep, fill=rgb(w["color"]), width=th)
        if w["show_value"]:
            f = font("sans", max(6, rnd(side * 0.22)))
            draw.text((bx + side / 2, by + side / 2), text_vals.get(w["metric"], ""),
                      fill=rgb(w["text_color"]), font=f, anchor="mm")
    elif t == "chart":
        hours = get_hourly()
        gap = 2 if ww >= 120 else 1
        bw = (ww - 23 * gap) / 24
        top = max((n for n, _ in hours), default=0) or 1
        for i, (n, b) in enumerate(hours):
            hn, hb = rnd(n / top * hh), rnd(b / top * hh)
            x0 = rnd(x + i * (bw + gap)); x1 = rnd(x + i * (bw + gap) + bw) - 1
            if hn > 0 and x1 >= x0:
                draw.rectangle((x0, y + hh - hn, x1, y + hh - 1), fill=rgb(w["color"]))
            if hb > 0 and x1 >= x0:
                draw.rectangle((x0, y + hh - hn, x1, y + hh - hn + hb - 1), fill=rgb(w["color2"]))
    elif t == "list":
        f = font(w["font"], w["size"])
        lh = rnd(w["size"] * 1.4)
        rows = max(1, hh // lh)
        for i, (label, count) in enumerate(get_list(w["source"])[:rows]):
            ly = y + i * lh
            room = ww
            if count is not None:
                c = f"{count:,}"
                draw.text((x + ww, ly), c, fill=rgb(w["color2"]), font=f, anchor="ra")
                room = ww - f.getlength(c) - 8
            if w["numbered"]:
                label = f"{i + 1}. {label}"
            draw.text((x, ly), fit(str(label), f, room), fill=rgb(w["color"]), font=f, anchor="la")
    elif t == "line":
        th, d = w["thickness"], w["direction"]
        if d in ("horizontal", "vertical"):   # straight lines are rectangles: exact on both sides
            if d == "horizontal":
                ly = y + (hh - th) // 2
                pieces = [(a, ly, b - a, th) for a, _, b, _ in dashes(x, 0, x + ww, 0, w["dash"])]
            else:
                lx = x + (ww - th) // 2
                pieces = [(lx, a, th, b - a) for _, a, _, b in dashes(0, y, 0, y + hh, w["dash"])]
            for px, py, pw, ph in pieces:
                px0, py0 = rnd(px), rnd(py)
                pw, ph = rnd(px + pw) - px0, rnd(py + ph) - py0
                if pw > 0 and ph > 0:
                    draw.rectangle((px0, py0, px0 + pw - 1, py0 + ph - 1), fill=rgb(w["color"]))
        else:
            y0, y1 = (y, y + hh) if d == "down" else (y + hh, y)
            for a, b, c, e in dashes(x, y0, x + ww, y1, w["dash"]):
                draw.line((a, b, c, e), fill=rgb(w["color"]), width=th)
    elif t == "ellipse":
        ow = w["outline_w"]
        draw.ellipse((x, y, x + ww - 1, y + hh - 1), fill=rgb(w["color"]) if w["filled"] else None,
                     outline=rgb(w["outline"]) if ow else None, width=ow)
    elif t == "gauge":
        cx, cy, r, start, sweep = gauge_geometry(x, y, ww, hh, w["style"])
        if r < 2:
            return
        th = max(1, min(w["thickness"], int(r)))
        box = (rnd(cx - r), rnd(cy - r), rnd(cx + r) - 1, rnd(cy + r) - 1)
        draw.arc(box, start, start + sweep, fill=rgb(w["track"]), width=th)
        part = sweep * max(0.0, min(100.0, pct_vals[w["metric"]])) / 100
        if part > 0:
            draw.arc(box, start, start + part, fill=rgb(w["color"]), width=th)
        if w["show_value"]:
            size = max(6, rnd(r * (0.36 if w["style"] == "half" else 0.42)))
            by = cy - r * 0.05 if w["style"] == "half" else cy + size * 0.35
            draw.text((cx, by), text_vals.get(w["metric"], ""), fill=rgb(w["text_color"]),
                      font=font("sans", size), anchor="ms")
    elif t == "meter":
        n, gap = w["segments"], w["gap"]
        lit = rnd(n * max(0.0, min(100.0, pct_vals[w["metric"]])) / 100)
        span = hh if w["vertical"] else ww
        seg = (span - gap * (n - 1)) / n
        for i in range(n):
            a, b = rnd(i * (seg + gap)), rnd(i * (seg + gap) + seg) - 1
            if b < a:
                continue
            col = w["track"] if i >= lit else w["color2"] if (i + 1) * 100 > w["hot_at"] * n else w["color"]
            if w["vertical"]:
                draw.rectangle((x, y + hh - 1 - b, x + ww - 1, y + hh - 1 - a), fill=rgb(col))
            else:
                draw.rectangle((x + a, y, x + b, y + hh - 1), fill=rgb(col))
    elif t == "spark":
        vals = series(get_hourly(), w["series"])
        th = w["thickness"]
        top = max(vals) or 1
        usable = max(1, hh - th)
        pts = [(x + i * (ww - 1) / 23, y + th / 2 + (1 - v / top) * usable) for i, v in enumerate(vals)]
        if w["filled"]:
            draw.polygon(pts + [(x + ww - 1, y + hh - 1), (x, y + hh - 1)], fill=rgb(w["fill"]))
        draw.line(pts, fill=rgb(w["color"]), width=th, joint="curve")
    elif t == "clock":
        side = min(ww, hh)
        r = side / 2
        cx, cy = x + ww / 2, y + hh / 2
        draw.ellipse((rnd(cx - r), rnd(cy - r), rnd(cx + r) - 1, rnd(cy + r) - 1), fill=rgb(w["face"]))
        for i in range(12):
            a = math.radians(i * 30)
            major = i % 3 == 0
            r0 = r * (0.72 if major else 0.8)
            draw.line((cx + math.sin(a) * r0, cy - math.cos(a) * r0,
                       cx + math.sin(a) * r * 0.9, cy - math.cos(a) * r * 0.9),
                      fill=rgb(w["ticks"]), width=max(1, rnd(side / (30 if major else 60))))
        now = datetime.now()
        for frac, length, width, col in ((((now.hour % 12) + now.minute / 60) / 12, 0.5, side / 18, w["hands"]),
                                         (now.minute / 60, 0.78, side / 30, w["accent"])):
            a = 2 * math.pi * frac
            draw.line((cx, cy, cx + math.sin(a) * r * length, cy - math.cos(a) * r * length),
                      fill=rgb(col), width=max(1, rnd(width)))
        d = max(2, side / 16)
        draw.ellipse((rnd(cx - d / 2), rnd(cy - d / 2), rnd(cx + d / 2) - 1, rnd(cy + d / 2) - 1),
                     fill=rgb(w["hands"]))
    elif t == "gradient":
        n = hh if w["direction"] == "down" else ww
        for i in range(n):
            col = mix(w["color"], w["color2"], i / (n - 1) if n > 1 else 0)
            if w["direction"] == "down":
                draw.rectangle((x, y + i, x + ww - 1, y + i), fill=col)
            else:
                draw.rectangle((x + i, y, x + i, y + hh - 1), fill=col)
    elif t == "pattern":
        sp, sz, col, kind = w["spacing"], w["size"], rgb(w["color"]), w["kind"]
        def box(bx, by, bw, bh):              # clipped to the widget
            x0, y0 = max(bx, x), max(by, y)
            x1, y1 = min(bx + bw, x + ww), min(by + bh, y + hh)
            if x1 > x0 and y1 > y0:
                draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=col)
        if kind == "dots":
            for j in range(0, hh, sp):
                for i in range(0, ww, sp):
                    box(x + i, y + j, sz, sz)
        elif kind == "lines":
            for j in range(0, hh, sp):
                box(x, y + j, ww, sz)
        elif kind == "grid":
            for j in range(0, hh, sp):
                box(x, y + j, ww, sz)
            for i in range(0, ww, sp):
                box(x + i, y, sz, hh)
        else:                                 # checks: every other square of side spacing
            for j in range(0, (hh + sp - 1) // sp):
                for i in range(j % 2, (ww + sp - 1) // sp, 2):
                    box(x + i * sp, y + j * sp, sp, sp)
    elif t == "indicator":
        col = rgb(w["color2"] if pct_vals[w["metric"]] >= w["threshold"] else w["color"])
        if w["shape"] == "dot":
            draw.ellipse((x, y, x + ww - 1, y + hh - 1), fill=col)
        else:
            rounded(draw, x, y, ww, hh, min(ww, hh) // 5, fill=col)
    elif t == "waffle":
        rows, cols = w["rows"], w["cols"]
        lit = rnd(rows * cols * max(0.0, min(100.0, pct_vals[w["metric"]])) / 100)
        for j, (y0, y1) in enumerate(cells(y, hh, rows, w["gap"])):
            for i, (x0, x1) in enumerate(cells(x, ww, cols, w["gap"])):
                if x1 >= x0 and y1 >= y0:
                    draw.rectangle((x + x0, y + y0, x + x1, y + y1),
                                   fill=rgb(w["color"] if j * cols + i < lit else w["track"]))
    elif t == "heat":
        vals = series(get_hourly(), w["series"])
        top = max(vals) or 1
        for v, (x0, x1) in zip(vals, cells(x, ww, 24, w["gap"])):
            if x1 >= x0:
                draw.rectangle((x + x0, y, x + x1, y + hh - 1), fill=mix(w["track"], w["color"], v / top))
    elif t == "answers":
        parts = get_answers()
        total = sum(parts.values())
        cols = [w["color"], w["color2"], w["color3"], w["color4"]]
        if w["style"] == "bar":
            px, acc = x, 0
            for k, col in zip(screens.ANSWERS, cols):
                acc += parts[k]
                end = rnd(x + ww * acc / total) if total else x
                if end > px:
                    draw.rectangle((px, y, end - 1, y + hh - 1), fill=rgb(col))
                px = max(px, end)
            return
        side = min(ww, hh)
        bx, by = x + (ww - side) // 2, y + (hh - side) // 2
        th = max(1, min(w["thickness"], side // 2))
        box = (bx, by, bx + side - 1, by + side - 1)
        start = -90.0
        for k, col in zip(screens.ANSWERS, cols):
            sweep = 360 * parts[k] / total if total else 0
            if sweep > 0:
                draw.arc(box, start, start + sweep, fill=rgb(col), width=th)
            start += sweep
        if w["show_value"]:
            draw.text((bx + side / 2, by + side / 2), text_vals.get("queries", ""), fill=rgb(w["text_color"]),
                      font=font("sans", max(6, rnd(side * 0.16))), anchor="mm")
    elif t == "bars":
        f = font(w["font"], w["size"])
        lh = rnd(w["size"] * 1.9)
        rows = get_list(w["source"])[:max(1, hh // lh)]
        top = max((n or 0 for _, n in rows), default=0) or 1
        for i, (label, n) in enumerate(rows):
            ly = y + i * lh
            bw = rnd(ww * (n or 0) / top)
            if bw > 0:
                rounded(draw, x, ly, bw, lh - 3, 3, fill=rgb(w["color"]))
            ty = ly + rnd(w["size"] * 0.36) - 1
            c = f"{n or 0:,}"
            draw.text((x + ww - 6, ty), c, fill=rgb(w["color2"]), font=f, anchor="ra")
            draw.text((x + 6, ty), fit(str(label), f, ww - f.getlength(c) - 20), fill=rgb(w["text_color"]),
                      font=f, anchor="la")


def render(layout):
    img = Image.new("RGB", (W, H), rgb(layout["bg"]))
    draw = ImageDraw.Draw(img)
    text_vals, pct_vals = values()
    for w in layout["widgets"]:
        try:
            draw_widget(draw, w, text_vals, pct_vals)
        except Exception as e:          # one bad widget shouldn't blank the screen
            print(f"widget {w.get('type')}: {e}")
    return img


# ---------------------------------------------------------- framebuffer
_R_HI = [v & 0xF8 for v in range(256)]
_G_HI = [v >> 5 for v in range(256)]
_G_LO = [(v & 0x1C) << 3 for v in range(256)]
_B_LO = [v >> 3 for v in range(256)]
FB_REFRESH = 60
_last_frame, _last_write = None, 0.0


def write_fb(img):
    """img to the framebuffer as little-endian RGB565; unchanged frames are skipped."""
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


def load(path):
    import json
    with open(path) as f:
        return screens.sanitize(json.load(f))


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    path = sys.argv[1]
    layout, mtime = load(path), os.path.getmtime(path)
    if psutil:
        psutil.cpu_percent()             # the first reading is always 0
    while True:
        try:
            m = os.path.getmtime(path)
            if m != mtime:
                layout, mtime = load(path), m
                print("layout reloaded")
        except (OSError, ValueError) as e:
            print("keeping the current layout:", e)
        write_fb(render(layout))
        time.sleep(UPDATE_INTERVAL)


if __name__ == "__main__":
    main()
