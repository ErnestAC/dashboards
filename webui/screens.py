"""User-made screens: the layout format, shared by the web UI (editor, saving) and
lcd_screen.py (drawing on the LCD).

A screen is JSON, never code:
  {"name": "My screen", "bg": "#0b0d12", "widgets": [{"type": "text", "x": 10, ...}, ...]}
Widgets are drawn in list order (later ones on top). sanitize() is the only way a
layout gets saved or drawn: unknown keys are dropped, values are clamped to range.
"""
import os
import re

WIDTH, HEIGHT = 480, 320
MAX_WIDGETS = 80
MAX_SCREENS = 100
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
COLOR_RE = re.compile(r"^#[0-9a-f]{6}$")

# Font faces offered in the editor: first file that exists wins. The web UI serves
# the same file to the browser, so the editor measures text exactly like the LCD.
_ROBOTO = ("/usr/share/fonts/truetype/roboto/", "/usr/share/fonts/truetype/roboto/unhinted/RobotoTTF/",
           "/usr/share/fonts/truetype/roboto/hinted/")
_DEJAVU = "/usr/share/fonts/truetype/dejavu/"
FONTS = {
    "sans":  [d + "Roboto-Bold.ttf" for d in _ROBOTO] + [_DEJAVU + "DejaVuSans-Bold.ttf"],
    "plain": [d + "Roboto-Regular.ttf" for d in _ROBOTO] + [_DEJAVU + "DejaVuSans.ttf"],
    "light": [d + "Roboto-Light.ttf" for d in _ROBOTO] + [_DEJAVU + "DejaVuSans-ExtraLight.ttf",
                                                          _DEJAVU + "DejaVuSans.ttf"],
    "condensed": [d + "RobotoCondensed-Bold.ttf" for d in _ROBOTO]
                 + [_DEJAVU + "DejaVuSansCondensed-Bold.ttf", _DEJAVU + "DejaVuSans-Bold.ttf"],
    "serif": [_DEJAVU + "DejaVuSerif-Bold.ttf", _DEJAVU + "DejaVuSerif.ttf"],
    "mono":  [_DEJAVU + "DejaVuSansMono-Bold.ttf", _DEJAVU + "DejaVuSansMono.ttf"],
}


def font_file(face):
    for path in FONTS.get(face, FONTS["sans"]):
        if os.path.isfile(path):
            return path
    return None


# Values a text widget can show as {key}: key -> (label in the editor, sample text)
METRICS = {
    "time":         ("Time", "19:28"),
    "date":         ("Date", "Tue 24 Nov"),
    "day":          ("Day of the week", "Tuesday"),
    "host":         ("Hostname", "pihole"),
    "ip":           ("IP address", "192.168.1.53"),
    "queries":      ("Queries today", "29,681"),
    "blocked":      ("Blocked today", "7,196"),
    "allowed":      ("Allowed today", "22,485"),
    "blocked_pct":  ("Blocked %", "24.2%"),
    "allowed_pct":  ("Allowed %", "75.8%"),
    "clients":      ("Clients today", "14"),
    "queries_hour": ("Queries this hour", "1,204"),
    "last_blocked": ("Last blocked domain", "ads.doubleclick.net"),
    "cpu":          ("CPU", "23%"),
    "mem":          ("Memory", "38%"),
    "disk":         ("Disk", "41%"),
    "temp":         ("Temperature", "52°C"),
    "uptime":       ("Uptime", "12d 7h"),
    "load":         ("Load average", "0.42"),
}

# Values a bar or ring can show: key -> (label, sample 0..100). Temperature is
# shown on a 0-85 °C scale.
PERCENTS = {
    "blocked_pct": ("Blocked %", 24.2),
    "allowed_pct": ("Allowed %", 75.8),
    "cpu":         ("CPU", 23.0),
    "mem":         ("Memory", 38.0),
    "disk":        ("Disk", 41.0),
    "temp":        ("Temperature (0–85 °C)", 61.6),
}

# What a 24-hour line chart can plot
SERIES = {
    "total":   "All queries",
    "blocked": "Blocked queries",
    "allowed": "Allowed queries",
    "pct":     "Blocked %",
}

# What a list widget can show: key -> label
SOURCES = {
    "last_blocked": "Latest blocked domains",
    "top_blocked":  "Top blocked domains today",
    "top_domains":  "Top domains today",
    "top_clients":  "Top clients today",
}

# The parts of today's queries an "answers" widget splits them into: key -> label
ANSWERS = {"blocked": "Blocked", "forwarded": "Forwarded", "cached": "From cache", "other": "Other"}

# Sample data so the editor shows something realistic
SAMPLE_HOURLY = [(310, 60), (200, 41), (160, 35), (150, 30), (170, 39), (380, 90), (820, 190),
                 (1300, 320), (1500, 360), (1400, 330), (1300, 310), (1400, 345), (1500, 370),
                 (1380, 330), (1300, 300), (1400, 350), (1600, 390), (1800, 440), (1900, 470),
                 (1880, 455), (1760, 430), (1500, 360), (1000, 240), (560, 130)]
SAMPLE_ANSWERS = {"blocked": 7196, "forwarded": 11300, "cached": 11185, "other": 0}
SAMPLE_LISTS = {
    "last_blocked": [("ads.doubleclick.net", None), ("telemetry.microsoft.com", None),
                     ("graph.facebook.com", None), ("app-measurement.com", None),
                     ("analytics.tiktok.com", None), ("pixel.adsafeprotected.com", None),
                     ("ads.yahoo.com", None), ("securepubads.g.doubleclick.net", None)],
    "top_blocked":  [("ads.doubleclick.net", 1032), ("telemetry.microsoft.com", 977),
                     ("graph.facebook.com", 905), ("app-measurement.com", 880),
                     ("securepubads.g.doubleclick.net", 860), ("analytics.tiktok.com", 812),
                     ("pixel.adsafeprotected.com", 790), ("ads.yahoo.com", 744)],
    "top_domains":  [("www.google.com", 3902), ("api.github.com", 3511), ("i.ytimg.com", 3120),
                     ("www.youtube.com", 2804), ("connectivity-check.ubuntu.com", 2410),
                     ("time.apple.com", 2066), ("netflix.com", 1750), ("spotify.com", 1422)],
    "top_clients":  [("living-room-tv", 8810), ("macbook-pro", 6420), ("iphone", 4770),
                     ("nas", 3520), ("work-laptop", 2660), ("ipad", 2030),
                     ("echo-kitchen", 1460), ("printer", 1170)],
}

# Widget types: property -> spec. Specs:
#   ("int", default, min, max)  ("color", default)  ("str", default, maxlen)
#   ("enum", default, choices)  ("bool", default)
_FACES = tuple(FONTS)
TYPES = {
    "rect": {
        "color": ("color", "#1f2430"), "radius": ("int", 8, 0, 160),
        "outline": ("color", "#2a3040"), "outline_w": ("int", 0, 0, 20),
    },
    "text": {
        "text": ("str", "Text", 200), "font": ("enum", "sans", _FACES),
        "size": ("int", 20, 6, 160), "color": ("color", "#e6e8ec"),
        "align": ("enum", "left", ("left", "center", "right")),
    },
    "bar": {
        "metric": ("enum", "blocked_pct", tuple(PERCENTS)), "color": ("color", "#ef5350"),
        "track": ("color", "#2a3040"), "radius": ("int", 4, 0, 80),
    },
    "ring": {
        "metric": ("enum", "blocked_pct", tuple(PERCENTS)), "color": ("color", "#ef5350"),
        "track": ("color", "#2a3040"), "thickness": ("int", 12, 1, 80),
        "show_value": ("bool", True), "text_color": ("color", "#e6e8ec"),
    },
    "chart": {
        "color": ("color", "#42a5f5"), "color2": ("color", "#ef5350"),
    },
    "list": {
        "source": ("enum", "last_blocked", tuple(SOURCES)), "font": ("enum", "sans", _FACES),
        "size": ("int", 14, 6, 60), "color": ("color", "#e6e8ec"), "color2": ("color", "#8a93a3"),
        "numbered": ("bool", False),
    },
    "line": {
        "direction": ("enum", "horizontal", ("horizontal", "vertical", "down", "up")),
        "color": ("color", "#2a3040"), "thickness": ("int", 2, 1, 40), "dash": ("int", 0, 0, 40),
    },
    "ellipse": {
        "color": ("color", "#1f2430"), "filled": ("bool", True),
        "outline": ("color", "#42a5f5"), "outline_w": ("int", 0, 0, 40),
    },
    "gauge": {
        "metric": ("enum", "cpu", tuple(PERCENTS)), "style": ("enum", "half", ("half", "wide")),
        "color": ("color", "#42a5f5"), "track": ("color", "#2a3040"),
        "thickness": ("int", 14, 1, 80), "show_value": ("bool", True),
        "text_color": ("color", "#e6e8ec"),
    },
    "meter": {
        "metric": ("enum", "cpu", tuple(PERCENTS)), "segments": ("int", 16, 2, 60),
        "gap": ("int", 3, 0, 20), "vertical": ("bool", False),
        "color": ("color", "#66bb6a"), "color2": ("color", "#ef5350"),
        "hot_at": ("int", 75, 0, 100), "track": ("color", "#2a3040"),
    },
    "spark": {
        "series": ("enum", "total", tuple(SERIES)), "color": ("color", "#42a5f5"),
        "thickness": ("int", 2, 1, 12), "filled": ("bool", True), "fill": ("color", "#16283d"),
    },
    "clock": {
        "face": ("color", "#171b23"), "ticks": ("color", "#8a93a3"),
        "hands": ("color", "#e6e8ec"), "accent": ("color", "#ef5350"),
    },
    "gradient": {
        "color": ("color", "#1d3550"), "color2": ("color", "#0b0d12"),
        "direction": ("enum", "down", ("down", "right")),
    },
    "pattern": {
        "kind": ("enum", "dots", ("dots", "grid", "lines", "checks")), "color": ("color", "#1f2430"),
        "spacing": ("int", 12, 2, 80), "size": ("int", 2, 1, 40),
    },
    "indicator": {
        "metric": ("enum", "temp", tuple(PERCENTS)), "threshold": ("int", 80, 0, 100),
        "shape": ("enum", "dot", ("dot", "square")),
        "color": ("color", "#66bb6a"), "color2": ("color", "#ef5350"),
    },
    "waffle": {
        "metric": ("enum", "blocked_pct", tuple(PERCENTS)), "rows": ("int", 10, 1, 20),
        "cols": ("int", 10, 1, 40), "gap": ("int", 2, 0, 20),
        "color": ("color", "#ef5350"), "track": ("color", "#2a3040"),
    },
    "heat": {
        "series": ("enum", "total", tuple(SERIES)), "gap": ("int", 2, 0, 20),
        "color": ("color", "#ffb74d"), "track": ("color", "#1f2430"),
    },
    "answers": {
        "style": ("enum", "donut", ("donut", "bar")), "thickness": ("int", 18, 1, 80),
        "color": ("color", "#ef5350"), "color2": ("color", "#42a5f5"),
        "color3": ("color", "#26c6aa"), "color4": ("color", "#6e7684"),
        "show_value": ("bool", True), "text_color": ("color", "#e6e8ec"),
    },
    "bars": {
        "source": ("enum", "top_blocked", tuple(k for k in SOURCES if k != "last_blocked")),
        "font": ("enum", "sans", _FACES), "size": ("int", 13, 6, 40),
        "color": ("color", "#3a1c22"), "text_color": ("color", "#e6e8ec"), "color2": ("color", "#8a93a3"),
    },
}
GEOMETRY = {"x": ("int", 0, -WIDTH, 2 * WIDTH), "y": ("int", 0, -HEIGHT, 2 * HEIGHT),
            "w": ("int", 100, 1, 2 * WIDTH), "h": ("int", 40, 1, 2 * HEIGHT)}
DEFAULT_SIZE = {"rect": (160, 90), "text": (200, 30), "bar": (200, 14), "ring": (100, 100),
                "chart": (300, 90), "list": (240, 120), "line": (200, 8), "ellipse": (100, 100),
                "gauge": (160, 90), "meter": (200, 20), "spark": (300, 80), "clock": (120, 120),
                "gradient": (200, 120), "pattern": (200, 120), "indicator": (20, 20), "waffle": (120, 120),
                "heat": (300, 24), "answers": (120, 120), "bars": (260, 120)}

STARTER = {
    "name": "Overview", "bg": "#0b0d12",
    "widgets": [
        {"type": "text", "x": 14, "y": 10, "w": 250, "h": 26, "text": "{host}", "size": 22},
        {"type": "text", "x": 266, "y": 14, "w": 200, "h": 20, "text": "{date}  {time}",
         "size": 15, "color": "#8a93a3", "align": "right"},
        {"type": "rect", "x": 10, "y": 46, "w": 225, "h": 110, "color": "#171b23"},
        {"type": "text", "x": 24, "y": 56, "w": 200, "h": 14, "text": "BLOCKED TODAY",
         "size": 11, "color": "#8a93a3"},
        {"type": "text", "x": 24, "y": 74, "w": 200, "h": 50, "text": "{blocked_pct}",
         "size": 44, "color": "#ef5350"},
        {"type": "bar", "x": 24, "y": 132, "w": 197, "h": 10},
        {"type": "rect", "x": 245, "y": 46, "w": 225, "h": 110, "color": "#171b23"},
        {"type": "ring", "x": 255, "y": 56, "w": 90, "h": 90, "metric": "cpu",
         "color": "#42a5f5", "thickness": 10},
        {"type": "text", "x": 355, "y": 66, "w": 110, "h": 16, "text": "{queries} queries",
         "size": 13},
        {"type": "text", "x": 355, "y": 88, "w": 110, "h": 16, "text": "{clients} clients",
         "size": 13},
        {"type": "text", "x": 355, "y": 110, "w": 110, "h": 16, "text": "{temp}", "size": 13,
         "color": "#66bb6a"},
        {"type": "rect", "x": 10, "y": 166, "w": 460, "h": 144, "color": "#171b23"},
        {"type": "text", "x": 24, "y": 176, "w": 300, "h": 14, "text": "QUERIES · LAST 24 HOURS",
         "size": 11, "color": "#8a93a3"},
        {"type": "chart", "x": 24, "y": 198, "w": 432, "h": 98},
    ],
}



def _t(kind, x, y, w, h, /, **props):
    return {"type": kind, "x": x, "y": y, "w": w, "h": h, **props}


DIM, PANEL, LINE = "#8a93a3", "#171b23", "#2a3040"
RED, BLUE, GREEN, AMBER, PURPLE = "#ef5350", "#42a5f5", "#66bb6a", "#ffb74d", "#ab47bc"

# Layouts offered by the editor's "Templates" button. Each is only a starting point:
# picking one copies it into the editor.
TEMPLATES = [
    STARTER,
    {"name": "Big number", "bg": "#0b0d12", "widgets": [
        _t("text", 16, 12, 220, 20, text="{host}", size=16, color=DIM),
        _t("text", 244, 12, 220, 20, text="{time}", size=16, align="right"),
        _t("text", 0, 58, 480, 16, text="BLOCKED TODAY", size=13, color=DIM, align="center"),
        _t("text", 0, 80, 480, 100, text="{blocked_pct}", size=96, color=RED, align="center"),
        _t("text", 0, 190, 480, 20, text="{blocked} of {queries} queries", size=16,
           font="plain", align="center"),
        _t("spark", 0, 232, 480, 88, series="blocked", color=RED, fill="#2a1518", thickness=3),
    ]},
    {"name": "System gauges", "bg": "#0b0d12", "widgets": [
        _t("text", 16, 12, 280, 26, text="{host}", size=22),
        _t("text", 264, 18, 200, 16, text="up {uptime} · load {load}", size=13, color=DIM, align="right"),
        _t("line", 16, 44, 448, 2, color=LINE),
        *[_t("gauge", 16 + i * 114, 62, 106, 62, metric=m, color=c, thickness=10)
          for i, (m, c) in enumerate((("cpu", BLUE), ("mem", GREEN), ("disk", AMBER), ("temp", RED)))],
        *[_t("text", 16 + i * 114, 132, 106, 14, text=label, size=11, color=DIM, align="center")
          for i, label in enumerate(("CPU", "MEMORY", "DISK", "TEMPERATURE"))],
        _t("rect", 16, 162, 448, 144, color=PANEL, radius=10),
        _t("text", 30, 174, 240, 14, text="QUERIES · LAST 24 HOURS", size=11, color=DIM),
        _t("text", 250, 173, 200, 14, text="{queries_hour} this hour", size=12, color=DIM, align="right"),
        _t("spark", 30, 196, 420, 96, series="total", color=BLUE, fill="#16283d"),
    ]},
    {"name": "Clock", "bg": "#0b0d12", "widgets": [
        _t("clock", 20, 24, 272, 272),
        _t("text", 312, 40, 156, 56, text="{time}", size=46, font="light"),
        _t("text", 312, 108, 156, 24, text="{day}", size=20),
        _t("text", 312, 134, 156, 20, text="{date}", size=15, font="plain", color=DIM),
        _t("line", 312, 168, 152, 2, color=LINE),
        _t("text", 312, 184, 156, 14, text="BLOCKED", size=11, color=DIM),
        _t("text", 312, 200, 156, 36, text="{blocked_pct}", size=30, color=RED),
        _t("text", 312, 244, 156, 14, text="QUERIES", size=11, color=DIM),
        _t("text", 312, 260, 156, 28, text="{queries}", size=24),
    ]},
    {"name": "Dial", "bg": "#0d0b14", "widgets": [
        _t("text", 16, 12, 220, 18, text="{host}", size=14, color=DIM),
        _t("text", 244, 12, 220, 18, text="{time}", size=14, align="right"),
        _t("gauge", 120, 32, 240, 206, metric="blocked_pct", style="wide", color=PURPLE,
           track="#241f33", thickness=22),
        _t("text", 0, 186, 480, 16, text="BLOCKED TODAY", size=12, color=DIM, align="center"),
        *[_t("text", i * 160, 252, 160, 28, text=v, size=24, align="center")
          for i, v in enumerate(("{queries}", "{blocked}", "{clients}"))],
        *[_t("text", i * 160, 284, 160, 14, text=v, size=11, color=DIM, align="center")
          for i, v in enumerate(("QUERIES", "BLOCKED", "CLIENTS"))],
        _t("line", 159, 254, 2, 44, direction="vertical", color="#241f33"),
        _t("line", 319, 254, 2, 44, direction="vertical", color="#241f33"),
    ]},
    {"name": "Top lists", "bg": "#0b0d12", "widgets": [
        _t("text", 16, 14, 212, 16, text="TOP BLOCKED", size=12, color=RED),
        _t("text", 252, 14, 212, 16, text="TOP CLIENTS", size=12, color=BLUE),
        _t("line", 16, 34, 212, 2, color="#4a2224"),
        _t("line", 252, 34, 212, 2, color="#1d3550"),
        _t("list", 16, 46, 212, 200, source="top_blocked", size=13, numbered=True),
        _t("list", 252, 46, 212, 200, source="top_clients", size=13, numbered=True),
        _t("rect", 0, 266, 480, 54, color=PANEL, radius=0),
        _t("text", 16, 283, 150, 22, text="{blocked_pct}", size=20, color=RED),
        _t("meter", 110, 288, 230, 14, metric="blocked_pct", segments=23, gap=2, color=RED,
           color2=RED, track=LINE),
        _t("text", 356, 283, 108, 22, text="{time}", size=20, align="right"),
    ]},
    {"name": "Terminal", "bg": "#050a05", "widgets": [
        _t("text", 14, 12, 300, 20, text="PI-HOLE // {host}", font="mono", size=15, color="#33ff66"),
        _t("text", 266, 13, 200, 18, text="{date} {time}", font="mono", size=13, color="#1f8f3a",
           align="right"),
        _t("line", 14, 38, 452, 2, color="#1f8f3a", dash=4),
        *[e for i, (label, m) in enumerate((("CPU", "cpu"), ("MEM", "mem"), ("DISK", "disk"),
                                            ("TEMP", "temp"), ("BLOCK", "blocked_pct")))
          for e in (_t("text", 14, 54 + i * 28, 70, 18, text=label, font="mono", size=14, color="#33ff66"),
                    _t("meter", 84, 55 + i * 28, 300, 16, metric=m, segments=25, gap=2,
                       color="#33ff66", color2="#ff5544", hot_at=80, track="#0f2a14"),
                    _t("text", 392, 54 + i * 28, 74, 18, text="{%s}" % m, font="mono", size=14,
                       color="#33ff66", align="right"))],
        _t("line", 14, 198, 452, 2, color="#1f8f3a", dash=4),
        _t("text", 14, 208, 452, 16, text="> tail blocked.log", font="mono", size=13, color="#1f8f3a"),
        _t("list", 14, 228, 452, 84, source="last_blocked", font="mono", size=13, color="#33ff66"),
    ]},
    {"name": "Paper", "bg": "#f4f1ea", "widgets": [
        _t("text", 20, 16, 280, 34, text="{day}", font="serif", size=28, color="#1d1d1f"),
        _t("text", 20, 52, 280, 20, text="{date}", font="plain", size=16, color="#6b6b6b"),
        _t("text", 290, 14, 170, 60, text="{time}", font="light", size=50, color="#1d1d1f", align="right"),
        _t("line", 20, 88, 440, 1, color="#c9c3b6", thickness=1),
        _t("ring", 20, 104, 120, 120, metric="blocked_pct", color="#d84a3a", track="#e4ded2",
           thickness=12, text_color="#1d1d1f"),
        _t("text", 160, 114, 300, 32, text="{blocked} blocked", font="serif", size=26, color="#1d1d1f"),
        _t("text", 160, 152, 300, 18, text="out of {queries} queries today", font="plain", size=14,
           color="#6b6b6b"),
        _t("text", 160, 174, 300, 18, text="from {clients} devices · {queries_hour} this hour",
           font="plain", size=14, color="#6b6b6b"),
        _t("line", 20, 240, 440, 1, color="#c9c3b6", thickness=1),
        _t("chart", 20, 252, 440, 56, color="#b9c6d2", color2="#d84a3a"),
    ]},
    {"name": "Rings", "bg": "#000000", "widgets": [
        _t("ring", 20, 26, 268, 268, metric="blocked_pct", color="#fa114f", track="#360816",
           thickness=26, show_value=False),
        _t("ring", 52, 58, 204, 204, metric="cpu", color="#a6ff00", track="#223600",
           thickness=26, show_value=False),
        _t("ring", 84, 90, 140, 140, metric="mem", color="#00d6ff", track="#002c36",
           thickness=26, show_value=False),
        _t("text", 114, 146, 80, 30, text="{time}", size=22, align="center"),
        *[e for i, (label, value, sub, col) in enumerate((
            ("BLOCKED", "{blocked_pct}", "{blocked} of {queries}", "#fa114f"),
            ("CPU", "{cpu}", "load {load}", "#a6ff00"),
            ("MEMORY", "{mem}", "{temp} · up {uptime}", "#00d6ff")))
          for e in (_t("text", 312, 40 + i * 90, 160, 16, text=label, size=13, color=col),
                    _t("text", 312, 58 + i * 90, 160, 40, text=value, size=34),
                    _t("text", 312, 98 + i * 90, 160, 16, text=sub, size=12, font="plain", color=DIM))],
    ]},
    {"name": "Equalizer", "bg": "#0e0a16", "widgets": [
        _t("text", 16, 12, 260, 22, text="{host}", size=18),
        _t("text", 244, 14, 220, 18, text="{time}", size=16, color=DIM, align="right"),
        *[e for i, (label, m, col) in enumerate((
            ("BLOCKED", "blocked_pct", "#ef5350"), ("CPU", "cpu", "#42a5f5"), ("MEMORY", "mem", "#66bb6a"),
            ("DISK", "disk", "#ffb74d"), ("TEMP", "temp", "#ab47bc")))
          for e in (_t("text", 16 + i * 92, 46, 80, 22, text="{%s}" % m, size=18, align="center"),
                    _t("meter", 30 + i * 92, 76, 52, 196, metric=m, segments=14, gap=4, vertical=True,
                       color=col, color2="#ffffff", hot_at=85, track="#221a30"),
                    _t("text", 16 + i * 92, 282, 80, 14, text=label, size=11, color=DIM, align="center"))],
        _t("line", 16, 306, 448, 1, color="#221a30", thickness=1),
    ]},
    {"name": "Night", "bg": "#000000", "widgets": [
        _t("text", 0, 70, 480, 120, text="{time}", font="light", size=112, color="#7a1a14", align="center"),
        _t("text", 0, 196, 480, 22, text="{day} · {date}", font="plain", size=17, color="#4a120e",
           align="center"),
        _t("line", 140, 240, 200, 1, color="#2a0a08", thickness=1),
        _t("text", 0, 256, 480, 18, text="{blocked} blocked · {queries} queries · {temp}", font="plain",
           size=14, color="#4a120e", align="center"),
    ]},
    {"name": "Split", "bg": "#0b0d12", "widgets": [
        _t("rect", 0, 0, 200, 320, color="#c62828", radius=0),
        _t("text", 18, 22, 170, 16, text="BLOCKED TODAY", size=13, color="#ffcdd2"),
        _t("text", 18, 44, 170, 50, text="{blocked}", size=44, color="#ffffff"),
        _t("text", 18, 100, 170, 22, text="{blocked_pct} of {queries}", size=16, font="plain",
           color="#ffcdd2"),
        _t("meter", 18, 136, 164, 10, metric="blocked_pct", segments=20, gap=2, color="#ffffff",
           color2="#ffffff", track="#8e1c1c"),
        _t("spark", 0, 200, 200, 120, series="blocked", color="#ffffff", fill="#a52222", thickness=2),
        _t("text", 18, 176, 170, 14, text="BLOCKED · LAST 24 H", size=10, color="#ffcdd2"),
        _t("text", 218, 22, 246, 16, text="MOST BLOCKED", size=13, color=DIM),
        _t("list", 218, 46, 246, 180, source="top_blocked", size=14),
        _t("line", 218, 240, 246, 1, color=LINE, thickness=1),
        _t("text", 218, 256, 246, 22, text="{host} · {time}", size=18),
        _t("text", 218, 284, 246, 16, text="{clients} devices · {temp} · up {uptime}", size=13,
           font="plain", color=DIM),
    ]},
    {"name": "Headline", "bg": "#f3efe6", "widgets": [
        _t("text", 0, 10, 480, 36, text="The Daily Block", font="serif", size=30, color="#1a1a1a",
           align="center"),
        _t("line", 16, 50, 448, 2, color="#1a1a1a"),
        _t("text", 16, 56, 220, 14, text="{day} · {date}", font="plain", size=11, color="#555555"),
        _t("text", 244, 56, 220, 14, text="{host} edition · {time}", font="plain", size=11,
           color="#555555", align="right"),
        _t("line", 16, 74, 448, 1, color="#1a1a1a", thickness=1),
        _t("text", 16, 86, 448, 34, text="{blocked} ads stopped today", font="serif", size=28,
           color="#1a1a1a"),
        _t("text", 16, 126, 448, 18, text="{blocked_pct} of {queries} lookups turned away", font="plain", size=14, color="#444444"),
        _t("line", 16, 156, 448, 1, color="#bdb6a6", thickness=1),
        _t("text", 16, 166, 280, 14, text="LATEST TURNED AWAY", size=11, color="#9c2b23"),
        _t("list", 16, 186, 280, 120, source="last_blocked", font="serif", size=14, color="#1a1a1a"),
        _t("line", 308, 166, 1, 140, direction="vertical", color="#bdb6a6", thickness=1),
        _t("text", 320, 166, 144, 14, text="WEATHER IN THE PI", size=11, color="#9c2b23"),
        _t("text", 320, 188, 144, 40, text="{temp}", font="serif", size=34, color="#1a1a1a"),
        _t("text", 320, 236, 144, 16, text="CPU {cpu} · RAM {mem}", font="plain", size=13, color="#444444"),
        _t("text", 320, 258, 144, 16, text="up {uptime}", font="plain", size=13, color="#444444"),
        _t("text", 320, 280, 144, 16, text="{ip}", font="plain", size=13, color="#444444"),
    ]},
    {"name": "Ops", "bg": "#0b0d12", "widgets": [
        _t("text", 12, 10, 200, 18, text="{host}", font="condensed", size=16),
        _t("text", 200, 12, 268, 16, text="{ip} · {date} {time}", font="mono", size=12, color=DIM,
           align="right"),
        *[e for i, (label, value, col) in enumerate((
            ("QUERIES", "{queries}", "#e6e8ec"), ("BLOCKED", "{blocked}", RED), ("RATE", "{blocked_pct}", RED),
            ("THIS HOUR", "{queries_hour}", BLUE)))
          for e in (_t("rect", 12 + i * 116, 36, 108, 54, color=PANEL, radius=6),
                    _t("text", 22 + i * 116, 44, 92, 12, text=label, size=10, color=DIM),
                    _t("text", 22 + i * 116, 60, 92, 24, text=value, font="condensed", size=22, color=col))],
        _t("rect", 12, 98, 456, 110, color=PANEL, radius=6),
        _t("text", 22, 106, 200, 12, text="ALLOWED · 24 H", size=10, color=DIM),
        _t("spark", 22, 122, 210, 78, series="allowed", color=BLUE, fill="#16283d"),
        _t("text", 248, 106, 200, 12, text="BLOCKED · 24 H", size=10, color=DIM),
        _t("spark", 248, 122, 210, 78, series="blocked", color=RED, fill="#2a1518"),
        *[e for i, (label, m) in enumerate((("CPU", "cpu"), ("MEM", "mem"), ("DISK", "disk"), ("TEMP", "temp")))
          for e in (_t("text", 12, 218 + i * 24, 50, 16, text=label, font="mono", size=12, color=DIM),
                    _t("meter", 62, 220 + i * 24, 140, 12, metric=m, segments=20, gap=2, color=GREEN,
                       color2=RED, track=LINE),
                    _t("text", 208, 218 + i * 24, 50, 16, text="{%s}" % m, font="mono", size=12,
                       align="right"))],
        _t("rect", 270, 216, 198, 94, color=PANEL, radius=6),
        _t("text", 280, 222, 180, 12, text="TOP CLIENTS", size=10, color=DIM),
        _t("list", 280, 238, 180, 70, source="top_clients", font="condensed", size=12),
    ]},
    {"name": "Mosaic", "bg": "#0b0d12", "widgets": [
        _t("gradient", 0, 0, 480, 64, color="#1d3550", color2="#0b0d12"),
        _t("pattern", 0, 0, 480, 64, kind="dots", color="#24405f", spacing=8, size=1),
        _t("text", 16, 12, 260, 26, text="{host}", size=22),
        _t("text", 264, 16, 200, 18, text="{day} · {time}", size=15, color=DIM, align="right"),
        _t("indicator", 16, 44, 10, 10, metric="temp", threshold=80),
        _t("text", 32, 41, 300, 14, text="{temp} · CPU {cpu} · up {uptime}", size=12, color=DIM),
        _t("waffle", 16, 76, 120, 120, metric="blocked_pct"),
        _t("text", 16, 204, 120, 26, text="{blocked_pct}", size=22, color=RED, align="center"),
        _t("text", 16, 232, 120, 12, text="BLOCKED", size=10, color=DIM, align="center"),
        _t("answers", 152, 76, 120, 120, thickness=16),
        _t("text", 152, 206, 120, 18, text="{allowed} allowed", size=13, align="center"),
        _t("text", 152, 232, 120, 12, text="ANSWERS TODAY", size=10, color=DIM, align="center"),
        _t("bars", 288, 76, 176, 156, source="top_blocked", font="condensed", size=12),
        _t("text", 16, 252, 300, 12, text="QUERIES · LAST 24 HOURS (BLOCKED BELOW)", size=10, color=DIM),
        _t("heat", 16, 268, 448, 22, series="total"),
        _t("heat", 16, 294, 448, 10, series="blocked", color=RED),
    ]},
    {"name": "Sunset", "bg": "#1b1035", "widgets": [
        _t("gradient", 0, 0, 480, 320, color="#1b1035", color2="#c2410c"),
        _t("text", 0, 36, 480, 100, text="{time}", font="light", size=84, color="#ffffff", align="center"),
        _t("text", 0, 136, 480, 22, text="{day} · {date}", font="plain", size=18, color="#ffd9c2",
           align="center"),
        _t("rect", 16, 184, 448, 120, color="#1b1035", radius=14),
        _t("waffle", 30, 198, 92, 92, metric="blocked_pct", color="#ff8a65", track="#33264d", gap=2),
        _t("text", 136, 202, 150, 36, text="{blocked_pct}", size=30, color="#ff8a65"),
        _t("text", 136, 242, 150, 16, text="blocked today", font="plain", size=13, color="#c9b8e8"),
        _t("text", 136, 262, 150, 16, text="{blocked} of {queries}", font="plain", size=13, color="#c9b8e8"),
        _t("text", 300, 200, 150, 12, text="LAST 24 HOURS", size=10, color="#c9b8e8"),
        _t("heat", 300, 216, 150, 30, color="#ff8a65", track="#33264d", gap=2),
        _t("text", 300, 258, 150, 16, text="{temp} · up {uptime}", font="plain", size=12, color="#c9b8e8"),
    ]},
    {"name": "Blueprint", "bg": "#0d3b66", "widgets": [
        _t("pattern", 0, 0, 480, 320, kind="grid", color="#15497a", spacing=16, size=1),
        _t("pattern", 0, 0, 480, 320, kind="grid", color="#1d5a91", spacing=80, size=1),
        _t("text", 16, 12, 300, 20, text="PI-HOLE // {host}", font="mono", size=15, color="#e0f0ff"),
        _t("text", 264, 14, 200, 16, text="{date} {time}", font="mono", size=12, color="#9cc4e8",
           align="right"),
        _t("line", 16, 38, 448, 1, color="#9cc4e8", thickness=1, dash=6),
        _t("answers", 24, 54, 150, 150, thickness=14, color="#ff8a80", color2="#e0f0ff",
           color3="#80d8ff", color4="#5c86ad", text_color="#e0f0ff"),
        _t("text", 24, 212, 150, 14, text="ANSWERS TODAY", font="mono", size=11, color="#9cc4e8",
           align="center"),
        _t("bars", 196, 56, 268, 160, source="top_domains", font="mono", size=12, color="#1d5a91",
           text_color="#e0f0ff", color2="#9cc4e8"),
        _t("line", 16, 236, 448, 1, color="#9cc4e8", thickness=1, dash=6),
        _t("text", 16, 248, 240, 14, text="QUERIES PER HOUR", font="mono", size=11, color="#9cc4e8"),
        _t("text", 224, 248, 240, 14, text="{queries} q · {blocked_pct} blk", font="mono", size=11,
           color="#9cc4e8", align="right"),
        _t("heat", 16, 266, 448, 18, color="#e0f0ff", track="#15497a"),
        _t("heat", 16, 290, 448, 10, series="blocked", color="#ff8a80", track="#15497a"),
    ]},
    {"name": "Health lights", "bg": "#0b0d12", "widgets": [
        _t("text", 16, 12, 280, 26, text="{host}", size=22),
        _t("text", 264, 18, 200, 16, text="{time}", size=15, color=DIM, align="right"),
        _t("line", 16, 46, 448, 2, color=LINE),
        *[e for i, (label, m, limit) in enumerate((("CPU", "cpu", 80), ("Memory", "mem", 85), ("Disk", "disk", 90),
                                                   ("Temperature", "temp", 80), ("Blocked", "blocked_pct", 50)))
          for e in (_t("indicator", 16, 62 + i * 40, 16, 16, metric=m, threshold=limit),
                    _t("text", 44, 60 + i * 40, 130, 20, text=label, size=16),
                    _t("meter", 180, 64 + i * 40, 200, 12, metric=m, segments=20, gap=2, color="#3f8f4a",
                       color2=RED, hot_at=limit, track=LINE),
                    _t("text", 390, 60 + i * 40, 74, 20, text="{%s}" % m, size=16, align="right"))],
        _t("line", 16, 262, 448, 1, color=LINE, thickness=1),
        _t("text", 16, 272, 448, 16, text="up {uptime} · load {load} · {ip}", size=13, color=DIM),
        _t("heat", 16, 296, 448, 14, color=GREEN),
    ]},
    {"name": "Heat", "bg": "#0b0d12", "widgets": [
        _t("text", 16, 12, 300, 20, text="THE LAST 24 HOURS", size=16),
        _t("text", 264, 14, 200, 18, text="{time}", size=15, color=DIM, align="right"),
        *[e for i, (label, series, col) in enumerate((("ALL QUERIES · {queries} today", "total", AMBER),
                                                      ("ALLOWED · {allowed}", "allowed", BLUE),
                                                      ("BLOCKED · {blocked} · {blocked_pct}", "blocked", RED)))
          for e in (_t("text", 16, 44 + i * 72, 448, 14, text=label, size=11, color=DIM),
                    _t("heat", 16, 60 + i * 72, 448, 42, series=series, color=col))],
        _t("text", 16, 262, 448, 12, text="TODAY'S ANSWERS · BLOCKED · FORWARDED · FROM CACHE", size=10,
           color=DIM),
        _t("answers", 16, 280, 448, 22, style="bar"),
    ]},
    {"name": "Leaderboard", "bg": "#0b0d12", "widgets": [
        _t("gradient", 0, 0, 480, 40, color="#2a1f4a", color2="#0b0d12", direction="right"),
        _t("text", 16, 11, 300, 20, text="LEADERBOARD · TODAY", size=16),
        _t("text", 264, 13, 200, 18, text="{time}", size=15, color=DIM, align="right"),
        *[e for i, (label, src, col, bar) in enumerate((("TOP DOMAINS", "top_domains", BLUE, "#16283d"),
                                                        ("TOP BLOCKED", "top_blocked", RED, "#3a1c22"),
                                                        ("TOP CLIENTS", "top_clients", GREEN, "#1b3320")))
          for e in (_t("text", 12 + i * 156, 48, 144, 14, text=label, size=11, color=col),
                    _t("line", 12 + i * 156, 64, 144, 2, color=col),
                    _t("bars", 12 + i * 156, 72, 144, 216, source=src, font="condensed", size=11, color=bar))],
        _t("text", 12, 298, 456, 14, text="{queries} queries · {blocked_pct} blocked · {clients} devices",
           size=12, color=DIM, align="center"),
    ]},
]

def _clean(spec, value):
    kind, default = spec[0], spec[1]
    if kind == "int":
        try:
            return max(spec[2], min(spec[3], int(round(float(value)))))
        except (TypeError, ValueError, OverflowError):
            return default
    if kind == "color":
        return value.lower() if isinstance(value, str) and COLOR_RE.match(value.lower()) else default
    if kind == "str":
        return value.replace("\n", " ")[:spec[2]] if isinstance(value, str) else default
    if kind == "enum":
        return value if value in spec[2] else default
    if kind == "bool":
        return value if isinstance(value, bool) else default
    return default


def new_widget(kind):
    w, h = DEFAULT_SIZE[kind]
    out = {"type": kind, "x": (WIDTH - w) // 2, "y": (HEIGHT - h) // 2, "w": w, "h": h}
    out.update({k: spec[1] for k, spec in TYPES[kind].items()})
    return out


def sanitize(layout):
    """A clean copy of layout, or ValueError if it isn't a screen at all."""
    if not isinstance(layout, dict) or not isinstance(layout.get("widgets"), list):
        raise ValueError("not a screen layout")
    if len(layout["widgets"]) > MAX_WIDGETS:
        raise ValueError(f"too many widgets (at most {MAX_WIDGETS})")
    name = _clean(("str", "", 40), layout.get("name")).strip() or "My screen"
    out = {"name": name, "bg": _clean(("color", "#000000"), layout.get("bg")), "widgets": []}
    for w in layout["widgets"]:
        if not isinstance(w, dict) or w.get("type") not in TYPES:
            continue
        clean = {"type": w["type"]}
        for k, spec in {**GEOMETRY, **TYPES[w["type"]]}.items():
            clean[k] = _clean(spec, w.get(k, spec[1]))
        out["widgets"].append(clean)
    return out


def slug(name):
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:32].strip("-")
    return s or "screen"


def meta():
    """Everything the editor needs to know, as JSON-friendly data."""
    return {
        "width": WIDTH, "height": HEIGHT, "max_widgets": MAX_WIDGETS,
        "metrics": {k: list(v) for k, v in METRICS.items()},
        "percents": {k: list(v) for k, v in PERCENTS.items()},
        "sources": SOURCES, "series": SERIES, "answers": ANSWERS, "fonts": list(FONTS),
        "types": {t: {k: list(spec) for k, spec in props.items()} for t, props in TYPES.items()},
        "new": {t: new_widget(t) for t in TYPES},
        "sample": {"hourly": SAMPLE_HOURLY, "lists": SAMPLE_LISTS, "answers": SAMPLE_ANSWERS},
        "starter": sanitize(STARTER),
        "templates": [sanitize(t) for t in TEMPLATES],
    }
