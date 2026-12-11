#!/usr/bin/env python3
"""
Render a living 16-bit pixel-art miniature of twin Leiden canal houses.

Data sources:
- Open-Meteo (Leiden: 52.1601 N, 4.4970 E, Europe/Amsterdam) for live weather,
  temperature, and sunrise/sunset times.
- GitHub GraphQL API for the last 11 days of contribution activity, mapped to
  the 11 facade windows.
- Astronomical synodic phase for the real moon phase and calendar month for
  seasonal foliage on the canal tree.
"""
import argparse
import json
import math
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from html import escape
from zoneinfo import ZoneInfo

from astronomy import MoonPhase, Time
from PIL import Image

W, H = 176, 158
FRAMES = 16
FRAME_MS = 135
LEIDEN_LAT = 52.1601
LEIDEN_LON = 4.4970
LEIDEN_TZ = ZoneInfo("Europe/Amsterdam")

BAYER4 = [
    [0, 8, 2, 10],
    [12, 4, 14, 6],
    [3, 11, 1, 9],
    [15, 7, 13, 5],
]


def clamp(v, lo=0, hi=255):
    return max(lo, min(hi, int(round(v))))


def lerp_col(c1, c2, t):
    t = max(0.0, min(1.0, t))
    return (
        clamp(c1[0] + (c2[0] - c1[0]) * t),
        clamp(c1[1] + (c2[1] - c1[1]) * t),
        clamp(c1[2] + (c2[2] - c1[2]) * t),
    )


def hash2(x, y, seed=130):
    n = (x * 374761393 + y * 668265263 + seed * 1442695041) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF) / 65535.0


def fetch_leiden_weather():
    url = (
        f"https://api.open-meteo.com/v1/forecast?"
        f"latitude={LEIDEN_LAT}&longitude={LEIDEN_LON}"
        f"&current=temperature_2m,weather_code,is_day,cloud_cover,precipitation"
        f"&daily=sunrise,sunset&forecast_days=1&timezone=Europe%2FAmsterdam"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "leiden-canal-profile/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        cur = data["current"]
        daily = data.get("daily", {})
        sunrise = daily.get("sunrise", [None])[0]
        sunset = daily.get("sunset", [None])[0]
        return {
            "temp": float(cur.get("temperature_2m", 10.0)),
            "code": int(cur["weather_code"]),
            "is_day": bool(cur.get("is_day", 0)),
            "cloud": int(cur.get("cloud_cover", 40)),
            "precip": float(cur.get("precipitation", 0.0)),
            "time": cur.get("time"),
            "sunrise": sunrise,
            "sunset": sunset,
        }
    except Exception as exc:
        if os.getenv("GITHUB_ACTIONS"):
            raise
        print(f"warn: open-meteo fetch failed ({exc}); using fallback", file=sys.stderr)
        now = datetime.now(LEIDEN_TZ)
        return {
            "temp": 9.0,
            "code": 2,
            "is_day": 8 <= now.hour < 18,
            "cloud": 50,
            "precip": 0.0,
            "time": now.strftime("%Y-%m-%dT%H:%M"),
            "sunrise": None,
            "sunset": None,
        }


def fetch_recent_commits(username, token):
    """Return 11 intensity values (0, 1, or 2) ordered most-recent day first."""
    if not token:
        if os.getenv("GITHUB_ACTIONS"):
            raise RuntimeError("Missing GITHUB_TOKEN for live contribution data")
        return [1, 0, 1, 2, 0, 1, 0, 1, 0, 0, 1]

    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            weeks {
              contributionDays {
                date
                contributionCount
              }
            }
          }
        }
      }
    }
    """
    payload = json.dumps({"query": query, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "leiden-canal-profile/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        if body.get("errors"):
            raise RuntimeError(body["errors"][0]["message"])
        weeks = body["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
        days = [d for w in weeks for d in w["contributionDays"]]
        if not days:
            raise ValueError("Empty contribution calendar")
        recent = list(reversed(days[-11:]))
        levels = []
        for d in recent:
            cnt = int(d["contributionCount"])
            if cnt >= 3:
                levels.append(2)
            elif cnt >= 1:
                levels.append(1)
            else:
                levels.append(0)
        while len(levels) < 11:
            levels.append(0)
        return levels[:11]
    except Exception as exc:
        if os.getenv("GITHUB_ACTIONS"):
            raise
        print(f"warn: github graphql fetch failed ({exc}); using fallback", file=sys.stderr)
        return [1, 0, 1, 2, 0, 1, 0, 1, 0, 0, 1]


def wmo_label(code):
    if code == 0:
        return "clear"
    if code in (1, 2):
        return "partly cloudy"
    if code == 3:
        return "overcast"
    if code in (45, 48):
        return "fog"
    if code in (51, 53, 55, 56, 57):
        return "drizzle"
    if code in (61, 63, 65, 66, 67):
        return "rain"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (80, 81, 82):
        return "showers"
    if code in (95, 96, 99):
        return "storm"
    return "overcast"


def choose_mode(weather, now_leiden):
    code = weather["code"]
    is_snow = code in (71, 73, 75, 77, 85, 86)
    is_rain = code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82, 95, 96, 99) or weather["precip"] >= 0.2

    # Check sunrise / sunset golden-hour window (+/- 50 minutes)
    is_golden = False
    for ts in (weather.get("sunrise"), weather.get("sunset")):
        if not ts:
            continue
        try:
            dt = datetime.fromisoformat(ts).replace(tzinfo=LEIDEN_TZ)
            if abs((now_leiden - dt).total_seconds()) <= 50 * 60:
                is_golden = True
        except ValueError:
            pass

    if is_snow:
        return "dusk_snow"
    if is_rain:
        return "day_rain" if weather["is_day"] else "night_rain"
    if is_golden:
        return "golden"
    if weather["is_day"]:
        return "day"
    if weather["cloud"] <= 45 and code in (0, 1):
        return "night_clear"
    return "night_overcast"


def moon_phase_fraction(dt_utc):
    """Return moon phase in [0, 1): 0=new, 0.25=first quarter, 0.5=full, 0.75=last quarter."""
    return MoonPhase(Time.Parse(dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ"))) / 360.0


def season_for_month(month):
    if month in (3, 4, 5):
        return "spring"
    if month in (6, 7, 8):
        return "summer"
    if month in (9, 10, 11):
        return "autumn"
    return "winter"


class Canvas:
    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.buf = [[None] * w for _ in range(h)]

    def px(self, x, y, col):
        if 0 <= x < self.w and 0 <= y < self.h and col is not None:
            self.buf[y][x] = col

    def get(self, x, y):
        if 0 <= x < self.w and 0 <= y < self.h:
            return self.buf[y][x]
        return None

    def blend(self, x, y, col, alpha):
        if not (0 <= x < self.w and 0 <= y < self.h):
            return
        cur = self.buf[y][x]
        if cur is None:
            if alpha >= 0.45:
                self.buf[y][x] = col
            return
        self.buf[y][x] = lerp_col(cur, col, alpha)

    def rect(self, x0, y0, x1, y1, col):
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                self.px(x, y, col)

    def dither_glow(self, cx, cy, radius, col, strength=0.65, phase=0.0, on_empty=False):
        r2 = radius * radius
        x0, x1 = max(0, int(cx - radius)), min(self.w - 1, int(cx + radius))
        y0, y1 = max(0, int(cy - radius)), min(self.h - 1, int(cy + radius))
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                cur = self.buf[y][x]
                dx, dy = x - cx, y - cy
                d2 = dx * dx + dy * dy
                if d2 >= r2:
                    continue
                falloff = (1.0 - math.sqrt(d2) / radius) ** 1.7
                a = falloff * strength * (1.0 + 0.06 * math.sin(phase))
                b = (BAYER4[y & 3][x & 3] + 0.5) / 16.0
                if cur is None:
                    if on_empty and a > b * 0.72:
                        self.buf[y][x] = col
                else:
                    if a > b * 0.52:
                        self.buf[y][x] = lerp_col(cur, col, min(0.85, a * 1.15))

    def to_image(self):
        im = Image.new("RGBA", (self.w, self.h), (0, 0, 0, 0))
        pix = im.load()
        for y in range(self.h):
            row = self.buf[y]
            for x in range(self.w):
                c = row[x]
                if c is not None:
                    pix[x, y] = (c[0], c[1], c[2], 255)
        return im


def seasonal_leaves(season, mode):
    if mode == "dusk_snow":
        return (182, 202, 224), (232, 242, 252), (110, 130, 156), None
    is_dayish = mode in ("day", "day_rain", "golden")
    if season == "spring":
        if is_dayish:
            return (92, 144, 88), (132, 178, 114), (58, 98, 64), (242, 198, 210)
        return (56, 92, 74), (84, 126, 98), (36, 62, 54), (222, 168, 186)
    if season == "summer":
        if is_dayish:
            return (68, 118, 72), (104, 152, 92), (44, 80, 54), None
        return (42, 74, 62), (66, 106, 84), (28, 50, 46), None
    if season == "autumn":
        if is_dayish:
            return (176, 104, 54), (218, 154, 72), (122, 62, 42), None
        return (132, 74, 52), (176, 112, 64), (84, 44, 42), None
    # winter
    if is_dayish:
        return (66, 96, 84), (96, 128, 110), (44, 66, 62), None
    return (42, 72, 64), (66, 102, 86), (28, 48, 46), None


def get_palettes(mode, season):
    l1, l2, l3, blossom = seasonal_leaves(season, mode)
    if mode in ("day", "day_rain"):
        cool = 0.22 if mode == "day_rain" else 0.0
        def cool_shift(c):
            return lerp_col(c, (104, 118, 138), cool)
        return {
            "outline": (26, 22, 34),
            "brick1_hi": cool_shift((198, 106, 82)),
            "brick1_mid": cool_shift((166, 78, 62)),
            "brick1_lo": cool_shift((126, 54, 50)),
            "brick1_mortar": cool_shift((146, 88, 76)),
            "brick2_hi": cool_shift((134, 114, 100)),
            "brick2_mid": cool_shift((102, 84, 78)),
            "brick2_lo": cool_shift((72, 60, 64)),
            "brick2_mortar": cool_shift((86, 74, 70)),
            "stone_hi": cool_shift((244, 236, 218)),
            "stone_mid": cool_shift((214, 200, 178)),
            "stone_lo": cool_shift((166, 150, 132)),
            "roof_hi": (72, 82, 102),
            "roof_lo": (48, 54, 72),
            "frame": cool_shift((246, 242, 234)),
            "frame_sh": cool_shift((192, 186, 174)),
            "glass_off1": (44, 60, 84),
            "glass_off2": (68, 90, 118),
            "door1": (32, 78, 62),
            "door1_hi": (50, 108, 86),
            "door2": (88, 52, 46),
            "door2_hi": (118, 72, 62),
            "quay_top": cool_shift((158, 152, 144)),
            "quay_top_hi": cool_shift((188, 180, 170)),
            "quay_wall1": cool_shift((118, 98, 88)),
            "quay_wall2": cool_shift((86, 72, 68)),
            "moss": (64, 104, 70),
            "iron": (32, 36, 48),
            "iron_hi": (76, 84, 102),
            "bike": (28, 32, 42),
            "bike_hi": (116, 126, 144),
            "tree_bark": (78, 60, 52),
            "tree_bark_hi": (106, 82, 68),
            "leaf1": l1,
            "leaf2": l2,
            "leaf3": l3,
            "blossom": blossom,
            "lamp_on": mode == "day_rain",
            "night_water": True,
            "water_top": (20, 32, 58),
            "water_bot": (11, 16, 34),
            "cloud_hi": (182, 194, 212) if mode == "day_rain" else (236, 240, 246),
            "cloud_lo": (128, 142, 166) if mode == "day_rain" else (186, 198, 214),
            "smoke_hi": (212, 218, 228),
            "smoke_lo": (162, 172, 188),
        }
    if mode == "golden":
        return {
            "outline": (26, 18, 30),
            "brick1_hi": (214, 118, 82),
            "brick1_mid": (172, 82, 64),
            "brick1_lo": (122, 52, 54),
            "brick1_mortar": (152, 92, 74),
            "brick2_hi": (148, 116, 98),
            "brick2_mid": (108, 82, 78),
            "brick2_lo": (72, 54, 62),
            "brick2_mortar": (92, 72, 68),
            "stone_hi": (252, 228, 192),
            "stone_mid": (222, 188, 152),
            "stone_lo": (164, 134, 114),
            "roof_hi": (78, 72, 96),
            "roof_lo": (48, 44, 66),
            "frame": (250, 234, 210),
            "frame_sh": (192, 172, 154),
            "glass_off1": (44, 48, 76),
            "glass_off2": (78, 74, 108),
            "door1": (34, 72, 60),
            "door1_hi": (54, 100, 82),
            "door2": (92, 50, 44),
            "door2_hi": (124, 70, 58),
            "quay_top": (154, 136, 128),
            "quay_top_hi": (196, 172, 152),
            "quay_wall1": (114, 88, 82),
            "quay_wall2": (80, 60, 64),
            "moss": (66, 96, 66),
            "iron": (32, 30, 44),
            "iron_hi": (86, 78, 96),
            "bike": (28, 26, 40),
            "bike_hi": (136, 122, 132),
            "tree_bark": (80, 56, 48),
            "tree_bark_hi": (118, 82, 64),
            "leaf1": lerp_col(l1, (196, 136, 72), 0.25),
            "leaf2": lerp_col(l2, (242, 186, 102), 0.35),
            "leaf3": l3,
            "blossom": blossom,
            "lamp_on": True,
            "night_water": True,
            "water_top": (28, 34, 64),
            "water_bot": (14, 17, 36),
            "cloud_hi": (246, 198, 162),
            "cloud_lo": (176, 126, 138),
            "smoke_hi": (232, 206, 192),
            "smoke_lo": (166, 144, 148),
        }
    if mode == "dusk_snow":
        return {
            "outline": (18, 16, 28),
            "brick1_hi": (158, 86, 78),
            "brick1_mid": (122, 62, 62),
            "brick1_lo": (84, 42, 50),
            "brick1_mortar": (104, 60, 62),
            "brick2_hi": (110, 94, 98),
            "brick2_mid": (78, 66, 76),
            "brick2_lo": (50, 44, 58),
            "brick2_mortar": (66, 56, 68),
            "stone_hi": (236, 238, 246),
            "stone_mid": (192, 198, 214),
            "stone_lo": (132, 140, 162),
            "roof_hi": (192, 206, 226),
            "roof_lo": (92, 106, 132),
            "frame": (234, 236, 244),
            "frame_sh": (162, 168, 184),
            "glass_off1": (26, 34, 56),
            "glass_off2": (44, 58, 86),
            "door1": (26, 58, 54),
            "door1_hi": (44, 82, 74),
            "door2": (68, 42, 46),
            "door2_hi": (92, 60, 62),
            "quay_top": (200, 208, 224),
            "quay_top_hi": (240, 246, 254),
            "quay_wall1": (86, 78, 88),
            "quay_wall2": (56, 52, 66),
            "moss": (54, 78, 70),
            "iron": (24, 28, 40),
            "iron_hi": (72, 80, 100),
            "bike": (22, 26, 36),
            "bike_hi": (122, 134, 156),
            "tree_bark": (60, 50, 54),
            "tree_bark_hi": (84, 70, 72),
            "leaf1": l1,
            "leaf2": l2,
            "leaf3": l3,
            "blossom": None,
            "lamp_on": True,
            "night_water": True,
            "water_top": (18, 28, 52),
            "water_bot": (10, 15, 30),
            "cloud_hi": (138, 150, 178),
            "cloud_lo": (88, 100, 128),
            "smoke_hi": (196, 206, 226),
            "smoke_lo": (134, 146, 170),
        }
    # night_clear / night_overcast / night_rain
    return {
        "outline": (14, 13, 24),
        "brick1_hi": (134, 68, 66),
        "brick1_mid": (98, 48, 52),
        "brick1_lo": (66, 32, 42),
        "brick1_mortar": (82, 46, 52),
        "brick2_hi": (92, 78, 84),
        "brick2_mid": (64, 54, 66),
        "brick2_lo": (42, 36, 50),
        "brick2_mortar": (54, 46, 58),
        "stone_hi": (200, 190, 178),
        "stone_mid": (150, 142, 136),
        "stone_lo": (102, 96, 100),
        "roof_hi": (48, 56, 76),
        "roof_lo": (28, 34, 50),
        "frame": (208, 200, 188),
        "frame_sh": (134, 128, 126),
        "glass_off1": (20, 28, 46),
        "glass_off2": (36, 48, 72),
        "door1": (24, 54, 50),
        "door1_hi": (40, 78, 68),
        "door2": (58, 36, 40),
        "door2_hi": (82, 52, 54),
        "quay_top": (94, 92, 100),
        "quay_top_hi": (128, 124, 132),
        "quay_wall1": (74, 64, 68),
        "quay_wall2": (48, 42, 52),
        "moss": (46, 74, 58),
        "iron": (22, 24, 34),
        "iron_hi": (66, 74, 92),
        "bike": (20, 22, 32),
        "bike_hi": (118, 126, 144),
        "tree_bark": (52, 42, 44),
        "tree_bark_hi": (74, 60, 60),
        "leaf1": l1,
        "leaf2": l2,
        "leaf3": l3,
        "blossom": blossom,
        "lamp_on": True,
        "night_water": True,
        "water_top": (17, 27, 48),
        "water_bot": (10, 15, 28),
        "cloud_hi": (96, 108, 138),
        "cloud_lo": (58, 68, 94),
        "smoke_hi": (156, 166, 190),
        "smoke_lo": (102, 112, 138),
    }


def draw_brick_wall(c, x0, y0, x1, y1, pal_prefix, pal, seed=1):
    hi = pal[f"{pal_prefix}_hi"]
    mid = pal[f"{pal_prefix}_mid"]
    lo = pal[f"{pal_prefix}_lo"]
    mortar = pal[f"{pal_prefix}_mortar"]
    for y in range(y0, y1 + 1):
        course = (y - y0) // 2
        is_mortar_row = ((y - y0) % 2 == 1)
        for x in range(x0, x1 + 1):
            bx = (x + (course % 2) * 2) // 4
            is_vert = ((x + (course % 2) * 2) % 4 == 0)
            h = hash2(bx, course, seed)
            edge_dist = min(x - x0, x1 - x)
            if is_mortar_row and hash2(x, y, seed + 7) > 0.35:
                col = mortar
            elif is_vert and hash2(x, y, seed + 13) > 0.5:
                col = mortar
            else:
                col = lo if h < 0.25 else (mid if h < 0.72 else hi)
            if edge_dist == 0:
                col = lerp_col(col, lo, 0.45)
            c.px(x, y, col)


def draw_window(c, x, y, w, h, intensity, pal, frame_idx, is_attic=False):
    for xx in range(x - 1, x + w + 1):
        c.px(xx, y - 1, pal["stone_mid"])
        c.px(xx, y + h, pal["stone_hi"])
        c.px(xx, y + h + 1, pal["stone_lo"])

    for yy in range(y, y + h):
        c.px(x, yy, pal["frame"])
        c.px(x + w - 1, yy, pal["frame_sh"])
    for xx in range(x, x + w):
        c.px(xx, y, pal["frame"])
        c.px(xx, y + h - 1, pal["frame_sh"])

    gx0, gx1 = x + 1, x + w - 2
    gy0, gy1 = y + 1, y + h - 2
    flicker = 0.0
    if is_attic and intensity > 0:
        flicker = 0.09 * math.sin(frame_idx * 2 * math.pi / FRAMES * 2.0 + 0.5)

    for yy in range(gy0, gy1 + 1):
        ty = (yy - gy0) / max(1, (gy1 - gy0))
        for xx in range(gx0, gx1 + 1):
            tx = (xx - gx0) / max(1, (gx1 - gx0))
            if intensity == 0:
                diag = abs((tx - 0.3) - (ty - 0.3))
                col = pal["glass_off2"] if diag < 0.16 else pal["glass_off1"]
                if ty < 0.3 and (tx < 0.25 or tx > 0.75):
                    col = lerp_col(col, (14, 16, 28), 0.5)
            elif intensity == 1:
                col = lerp_col((194, 122, 54), (244, 190, 96), ty * 0.8 + 0.1)
                if tx < 0.22 and ty < 0.45:
                    col = lerp_col(col, (124, 68, 42), 0.55)
            else:
                col = lerp_col((232, 162, 74), (255, 234, 156), min(1.0, ty * 0.9 + 0.15 + flicker))
                if is_attic and yy >= gy1 - 1 and abs(xx - (gx0 + gx1) // 2) <= 1:
                    col = lerp_col(col, (255, 250, 228), 0.7)
                elif tx > 0.76 and ty < 0.4:
                    col = lerp_col(col, (162, 92, 46), 0.5)
            c.px(xx, yy, col)

    mid_x = x + w // 2
    mid_y = y + h // 2
    for yy in range(gy0, gy1 + 1):
        c.px(mid_x, yy, pal["frame_sh"] if intensity == 0 else (238, 226, 204))
    for xx in range(gx0, gx1 + 1):
        c.px(xx, mid_y, pal["frame"] if intensity == 0 else (246, 236, 218))


def draw_door(c, x, y, w, h, door_key, pal):
    for yy in range(y - 1, y + h):
        c.px(x - 1, yy, pal["frame"])
        c.px(x + w, yy, pal["frame_sh"])
    for xx in range(x - 1, x + w + 1):
        c.px(xx, y - 1, pal["frame"])
    for yy in range(y, y + 3):
        for xx in range(x, x + w):
            c.px(xx, yy, (232, 178, 96) if pal["lamp_on"] else pal["glass_off2"])
    for xx in range(x, x + w):
        c.px(xx, y + 3, pal["frame"])
    d_lo = pal[door_key]
    d_hi = pal[f"{door_key}_hi"]
    for yy in range(y + 4, y + h):
        for xx in range(x, x + w):
            is_panel = (x + 1 <= xx <= x + w - 2) and ((y + 5 <= yy <= y + 8) or (y + 10 <= yy <= y + h - 2))
            c.px(xx, yy, d_hi if is_panel else d_lo)
    c.px(x + w - 2, y + 9, (236, 198, 102))
    c.rect(x - 2, y + h, x + w + 1, y + h, pal["stone_hi"])


def draw_bicycle(c, bx, by, pal):
    dark = pal["bike"]
    hi = pal["bike_hi"]
    for cx in (bx, bx + 12):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                d = math.hypot(dx, dy)
                if 2.9 <= d <= 4.0:
                    c.px(cx + dx, by + dy, dark)
                elif d < 1.1:
                    c.px(cx + dx, by + dy, hi)
        c.px(cx - 2, by, hi)
        c.px(cx + 2, by, hi)
        c.px(cx, by - 2, hi)
        c.px(cx, by + 2, hi)
    for i in range(6):
        c.px(bx + i, by - i, dark)
        c.px(bx + 5 + i, by - 5, hi if i % 2 == 0 else dark)
        c.px(bx + 5 + i, by - 4, dark)
    for i in range(7):
        c.px(bx + 5 + i // 3, by - 1 - i, dark)
        c.px(bx + 12 - i // 3, by - i, dark)
    c.px(bx + 9, by - 7, hi)
    c.px(bx + 8, by - 7, dark)
    c.px(bx + 10, by - 7, dark)
    c.px(bx + 4, by - 7, (124, 72, 48))
    c.px(bx + 5, by - 7, (152, 92, 62))
    c.px(bx + 6, by - 7, (104, 58, 40))
    for xx in range(bx - 3, bx + 2):
        c.px(xx, by - 4, hi)


def draw_streetlamp(c, lx, base_y, pal):
    dark = pal["iron"]
    hi = pal["iron_hi"]
    c.rect(lx - 2, base_y - 2, lx + 2, base_y, dark)
    c.rect(lx - 1, base_y - 6, lx + 1, base_y - 3, dark)
    c.px(lx - 1, base_y - 5, hi)
    for yy in range(base_y - 26, base_y - 6):
        c.px(lx, yy, dark)
        if yy % 4 == 0:
            c.px(lx - 1, yy, hi)
    c.rect(lx - 2, base_y - 23, lx + 2, base_y - 23, dark)
    ly = base_y - 31
    c.rect(lx - 2, ly + 4, lx + 2, ly + 4, dark)
    c.rect(lx - 3, ly, lx + 3, ly, dark)
    c.rect(lx - 2, ly - 1, lx + 2, ly - 1, hi)
    c.px(lx, ly - 2, dark)
    for yy in range(ly + 1, ly + 4):
        for xx in range(lx - 2, lx + 3):
            if xx in (lx - 2, lx + 2):
                c.px(xx, yy, dark)
            else:
                if pal["lamp_on"]:
                    core = (255, 250, 212) if (xx == lx and yy == ly + 2) else (255, 206, 110)
                    c.px(xx, yy, core)
                else:
                    c.px(xx, yy, (186, 208, 224))
    return lx, ly + 2


def draw_canal_tree(c, tx, base_y, pal, frame_idx):
    bark = pal["tree_bark"]
    bark_hi = pal["tree_bark_hi"]
    c.rect(tx - 1, base_y - 1, tx + 2, base_y, bark)
    pts = [
        (tx, base_y - 1), (tx, base_y - 6), (tx + 1, base_y - 12),
        (tx + 3, base_y - 17), (tx + 5, base_y - 22), (tx + 7, base_y - 26),
    ]
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        steps = max(abs(x1 - x0), abs(y1 - y0)) + 1
        for s in range(steps):
            x = int(round(x0 + (x1 - x0) * s / steps))
            y = int(round(y0 + (y1 - y0) * s / steps))
            c.px(x, y, bark)
            if y > base_y - 17:
                c.px(x + 1, y, bark_hi if s % 2 == 0 else bark)
    for s in range(8):
        c.px(tx + 1 - s, base_y - 16 - s // 2, bark)
        c.px(tx + 4 + s, base_y - 19 - s // 2, bark)

    sway = int(round(math.sin(frame_idx * 2 * math.pi / FRAMES) * 0.9))
    clusters = [
        (tx - 4 + sway, base_y - 23, 6, 4),
        (tx + 3 + sway, base_y - 29, 7, 5),
        (tx + 10 + sway, base_y - 25, 7, 4),
        (tx + 12 + sway, base_y - 20, 5, 3),
        (tx + 6 + sway, base_y - 33, 5, 3),
    ]
    blossom = pal.get("blossom")
    for cx, cy, rx, ry in clusters:
        for dy in range(-ry, ry + 1):
            for dx in range(-rx, rx + 1):
                d = (dx / rx) ** 2 + (dy / ry) ** 2
                n = hash2(cx + dx, cy + dy, 97)
                if d <= 0.80 + n * 0.36:
                    if blossom and n > 0.90:
                        col = blossom
                    elif dy < -ry * 0.25 and n > 0.32:
                        col = pal["leaf2"]
                    elif dy > ry * 0.32 or n < 0.24:
                        col = pal["leaf3"]
                    else:
                        col = pal["leaf1"]
                    c.px(cx + dx, cy + dy, col)


def draw_real_moon(c, mx, my, phase_frac):
    """Draw realistic pixel moon matching the current lunar phase (0..1)."""
    # New moon (within 3% of 0/1): subtle dark outline not shown
    if phase_frac < 0.03 or phase_frac > 0.97:
        return
    r = 5.2
    # Illumination angle: 0=new, 0.5=full
    angle = phase_frac * 2.0 * math.pi
    cos_a = math.cos(angle)
    waxing = phase_frac < 0.5
    for dy in range(-6, 7):
        for dx in range(-6, 7):
            dist = math.hypot(dx, dy)
            if dist > r:
                continue
            # Sphere z-coordinate and terminator boundary
            y_norm = dy / r
            x_edge = math.sqrt(max(0.0, 1.0 - y_norm * y_norm))
            x_term = x_edge * cos_a
            x_norm = dx / r
            if waxing:
                lit = x_norm >= x_term
            else:
                lit = x_norm <= -x_term
            if lit:
                col = (248, 236, 192) if dist < 4.3 else (206, 190, 148)
                # Subtle lunar mare texture on fuller phases
                if hash2(mx + dx, my + dy, 811) > 0.78 and dist < 3.8:
                    col = lerp_col(col, (186, 174, 144), 0.35)
                c.px(mx + dx, my + dy, col)


def draw_soft_cloud(c, cx, cy, size, pal):
    blobs = [
        (0, 0, int(size * 1.15), int(size * 0.52)),
        (-int(size * 0.68), 2, int(size * 0.68), int(size * 0.38)),
        (int(size * 0.72), 2, int(size * 0.72), int(size * 0.36)),
    ]
    for bx, by, rx, ry in blobs:
        for dy in range(-ry, ry + 1):
            for dx in range(-rx, rx + 1):
                d = (dx / max(1, rx)) ** 2 + (dy / max(1, ry)) ** 2
                if d <= 1.0:
                    px, py = cx + bx + dx, cy + by + dy
                    if c.get(px, py) is not None:
                        continue
                    col = pal["cloud_hi"] if dy < 0 else pal["cloud_lo"]
                    if dy == 0 and (BAYER4[py & 3][px & 3] > 8):
                        col = pal["cloud_hi"]
                    c.px(px, py, col)


def add_keyline(c, outline_col):
    to_draw = []
    for y in range(1, c.h - 1):
        for x in range(1, c.w - 1):
            if c.buf[y][x] is not None:
                continue
            if (c.buf[y - 1][x] is not None or c.buf[y + 1][x] is not None or
                    c.buf[y][x - 1] is not None or c.buf[y][x + 1] is not None):
                to_draw.append((x, y))
    for x, y in to_draw:
        c.buf[y][x] = outline_col


def render_frame(frame_idx, mode, season, moon_frac, commit_levels):
    pal = get_palettes(mode, season)
    c = Canvas(W, H)
    t = frame_idx / FRAMES
    phase = t * 2.0 * math.pi
    quay_y = 102

    # --- 1. TWIN LEIDEN CANAL HOUSES ---
    for step_y in range(25, 48):
        inset = max(0, (48 - step_y) // 2)
        c.rect(42 + inset, step_y, 85 - inset, step_y, pal["roof_lo"] if step_y % 2 else pal["roof_hi"])

    steps = [
        (61, 21, 68, 26),
        (56, 27, 73, 33),
        (51, 34, 78, 39),
        (46, 40, 83, 45),
        (43, 46, 86, quay_y - 1),
    ]
    for sx0, sy0, sx1, sy1 in steps:
        draw_brick_wall(c, sx0, sy0, sx1, sy1, "brick1", pal, seed=101)
    for sx0, sy0, sx1, sy1 in steps[:-1]:
        c.rect(sx0 - 1, sy0, sx1 + 1, sy0, pal["stone_hi"])
        c.rect(sx0 - 1, sy0 + 1, sx0 + 2, sy0 + 1, pal["stone_mid"])
        c.rect(sx1 - 2, sy0 + 1, sx1 + 1, sy0 + 1, pal["stone_mid"])
    c.rect(63, 19, 66, 20, pal["stone_hi"])
    c.px(64, 18, pal["stone_hi"])
    c.px(65, 18, pal["stone_mid"])
    c.rect(64, 24, 65, 25, (72, 48, 36))
    c.px(64, 26, pal["iron_hi"])
    c.px(65, 27, pal["iron"])
    c.px(64, 28, pal["iron"])

    draw_brick_wall(c, 47, 27, 51, 37, "brick1", pal, seed=202)
    c.rect(46, 26, 52, 26, pal["stone_mid"])
    if mode == "dusk_snow":
        c.rect(46, 25, 52, 25, (238, 244, 252))

    for ry in range(36, 50):
        c.rect(88, ry, 127 - (50 - ry) // 3, ry, pal["roof_hi"] if ry % 2 else pal["roof_lo"])
    bell_rows = [
        (104, 111, 31, 33),
        (101, 114, 34, 37),
        (98, 117, 38, 41),
        (94, 121, 42, 45),
        (89, 126, 46, 49),
    ]
    for bx0, bx1, by0, by1 in bell_rows:
        draw_brick_wall(c, bx0, by0, bx1, by1, "brick2", pal, seed=303)
    draw_brick_wall(c, 87, 50, 128, quay_y - 1, "brick2", pal, seed=303)
    c.rect(103, 30, 112, 30, pal["stone_hi"])
    for bx0, bx1, by0, by1 in bell_rows:
        c.px(bx0 - 1, by0, pal["stone_hi"])
        c.px(bx0, by0, pal["stone_mid"])
        c.px(bx1 + 1, by0, pal["stone_hi"])
        c.px(bx1, by0, pal["stone_mid"])
    c.rect(87, 49, 129, 49, pal["stone_hi"])
    c.rect(87, 50, 128, 50, pal["stone_lo"])
    c.rect(107, 33, 108, 34, (72, 48, 36))
    c.px(107, 35, pal["iron"])

    if mode == "dusk_snow":
        for sx0, sy0, sx1, sy1 in steps[:-1]:
            c.rect(sx0 - 1, sy0 - 1, sx1 + 1, sy0 - 1, (238, 244, 252))
        c.rect(103, 29, 112, 29, (238, 244, 252))
        c.rect(88, 48, 128, 48, (234, 240, 250))

    # --- 2. 11 COMMIT-LIT WINDOWS ---
    win_specs = [
        (60, 32, 9, 10, True),
        (48, 50, 10, 13, False),
        (71, 50, 10, 13, False),
        (48, 68, 10, 13, False),
        (71, 68, 10, 13, False),
        (68, 86, 12, 12, False),
        (103, 39, 9, 8, True),
        (93, 55, 10, 13, False),
        (112, 55, 10, 13, False),
        (93, 73, 10, 12, False),
        (112, 73, 10, 12, False),
    ]
    lit_windows = []
    for idx, (wx, wy, ww, wh, is_attic) in enumerate(win_specs):
        lvl = commit_levels[idx] if idx < len(commit_levels) else 0
        draw_window(c, wx, wy, ww, wh, lvl, pal, frame_idx, is_attic=is_attic)
        if lvl > 0:
            lit_windows.append((wx + ww // 2, wy + wh // 2, lvl))

    draw_door(c, 49, 86, 9, 14, "door1", pal)
    draw_door(c, 114, 88, 8, 12, "door2", pal)
    # Right ground window echoes most recent active level if any
    ground_r_lvl = max(commit_levels[:3]) if any(commit_levels[:3]) else commit_levels[-1]
    draw_window(c, 93, 88, 11, 10, 1 if ground_r_lvl > 0 else 0, pal, frame_idx)

    # --- 3. QUAY, FLANK RAILINGS, BOLLARDS, BICYCLE, LAMP, TREE ---
    quay_x0, quay_x1 = 16, 158
    for y in range(101, 105):
        for x in range(quay_x0, quay_x1 + 1):
            col = pal["quay_top_hi"] if (y == 101 or (x + y) % 5 == 0) else pal["quay_top"]
            c.px(x, y, col)

    for rx0, rx1 in ((quay_x0 + 2, 41), (130, quay_x1 - 2)):
        for x in range(rx0, rx1 + 1):
            c.px(x, 96, pal["iron"])
            if (x - rx0) % 5 == 0 or x == rx1:
                for yy in range(96, 102):
                    c.px(x, yy, pal["iron"])
    for bx in (44, 65, 108, 127):
        c.rect(bx, 97, bx + 1, 101, pal["iron"])
        c.px(bx, 97, pal["iron_hi"])

    draw_canal_tree(c, 139, 101, pal, frame_idx)
    draw_bicycle(c, 79, 98, pal)
    lamp_cx, lamp_cy = draw_streetlamp(c, 28, 101, pal)

    for y in range(105, 113):
        for x in range(quay_x0 + 1, quay_x1):
            h = hash2(x // 3, y, 404)
            col = pal["quay_wall1"] if h > 0.45 else pal["quay_wall2"]
            if y >= 110 and hash2(x, y, 505) > 0.42:
                col = pal["moss"]
            if y == 105:
                col = lerp_col(col, pal["outline"], 0.35)
            c.px(x, y, col)
    c.rect(58, 108, 60, 110, pal["iron"])
    c.px(59, 109, pal["quay_wall1"])
    c.rect(122, 108, 124, 110, pal["iron"])
    c.px(123, 109, pal["quay_wall1"])

    if pal["lamp_on"]:
        c.dither_glow(lamp_cx, 102, 16, (255, 186, 88), strength=0.45, phase=phase)
        for wx, wy, lvl in lit_windows:
            c.dither_glow(wx, wy, 10 if lvl == 1 else 13, (255, 186, 84), strength=0.20 if lvl == 1 else 0.34, phase=phase)

    # --- 4. FLOATING CANAL WATER + SHIMMERING REFLECTIONS ---
    water_y0, water_y1 = 113, 147
    for wy in range(water_y0, water_y1 + 1):
        depth = (wy - water_y0) / (water_y1 - water_y0)
        taper = int(max(0, (depth - 0.52) * 18))
        wx0 = quay_x0 + 1 + taper
        wx1 = quay_x1 - 1 - taper
        base_water = lerp_col(pal["water_top"], pal["water_bot"], depth)
        src_y = int(round(101 - (wy - water_y0) * 2.1))
        wave_dx = int(round(math.sin(wy * 0.62 + phase) * (0.75 + depth * 1.1)))

        for wx in range(wx0, wx1 + 1):
            col = base_water
            rx = wx + wave_dx
            if 0 <= src_y < 102 and 0 <= rx < W:
                src = c.buf[src_y][rx]
                if src is not None:
                    is_warm = (src[0] > 180 and src[1] > 115 and src[2] < 195)
                    if is_warm:
                        shimmer = 0.58 + 0.32 * math.sin(wx * 0.65 + wy * 0.9 + phase)
                        col = lerp_col(base_water, (255, 198, 96), min(0.86, shimmer * (1.0 - depth * 0.42)))
                    else:
                        col = lerp_col(base_water, (src[0] // 2, src[1] // 2, min(255, src[2] // 2 + 18)), 0.30 * (1.0 - depth * 0.5))

            if pal["lamp_on"]:
                dx_lamp = abs(wx - (lamp_cx + wave_dx))
                if dx_lamp <= 4.0 and depth < 0.78:
                    lamp_shimmer = (1.0 - dx_lamp / 4.5) * (1.0 - depth / 0.85) * (0.55 + 0.45 * math.sin(wy * 0.95 + phase))
                    if lamp_shimmer > 0.18:
                        col = lerp_col(col, (255, 206, 108), min(0.82, lamp_shimmer))

            if pal["night_water"] and depth > 0.22:
                if hash2(wx, wy, 777) > 0.992:
                    tw = 0.45 + 0.55 * math.sin(phase + wx * 0.9)
                    col = lerp_col(col, (226, 234, 255), tw * 0.78)

            if (wy - water_y0) % 5 == 0 and math.sin(wx * 0.24 + wy + phase) > 0.87:
                col = lerp_col(col, (76, 110, 156), 0.36)
            if wy == water_y0:
                col = lerp_col(col, (108, 134, 168), 0.42)
            c.px(wx, wy, col)

    for x in range(quay_x0 + 1 + 8, quay_x1 - 1 - 8):
        c.px(x, water_y1 + 1, (20, 22, 36))

    # Tiny folded white origami paper boat
    boat_x = int(round(62 + math.sin(phase) * 3.5))
    boat_y = 123 + (1 if math.sin(phase * 2.0) > 0.3 else 0)
    for dx in range(-3, 4):
        c.px(boat_x + dx, boat_y + 2, lerp_col(c.get(boat_x + dx, boat_y + 2) or (20, 30, 50), (146, 168, 198), 0.38))
    for dx in range(-3, 4):
        c.px(boat_x + dx, boat_y + 1, (204, 212, 224))
    for dx in range(-4, 5):
        c.px(boat_x + dx, boat_y, (242, 240, 234))
    c.px(boat_x - 1, boat_y - 1, (248, 246, 240))
    c.px(boat_x, boat_y - 1, (255, 254, 250))
    c.px(boat_x + 1, boat_y - 1, (224, 222, 216))
    c.px(boat_x, boat_y - 2, (255, 254, 250))

    # --- 5. CRISP 1PX KEYLINE AROUND SOLID DIORAMA ---
    add_keyline(c, pal["outline"])

    # --- 6. ETHEREAL SKY, SMOKE, REAL MOON PHASE & WEATHER ---
    if pal["lamp_on"]:
        c.dither_glow(lamp_cx, lamp_cy, 8, (242, 188, 92), strength=0.38, phase=phase, on_empty=True)
        if mode not in ("night_rain", "day_rain"):
            moth_x = int(round(lamp_cx + math.cos(phase) * 5.2))
            moth_y = int(round(lamp_cy + math.sin(phase * 2.0) * 2.4 - 1))
            c.px(moth_x, moth_y, (255, 244, 202))

    # Chimney smoke
    for p in range(5):
        age = (t + p / 5.0) % 1.0
        sy = int(round(23 - age * 18))
        sx = int(round(49 + math.sin(age * 4.5 + p) * 2.4 + age * 6.5))
        rad = 1.0 + age * 2.0
        if age < 0.88:
            for dy in range(-3, 4):
                for dx in range(-3, 4):
                    if math.hypot(dx, dy) <= rad and c.get(sx + dx, sy + dy) is None:
                        if BAYER4[(sy + dy) & 3][(sx + dx) & 3] > int(age * 13):
                            c.px(sx + dx, sy + dy, pal["smoke_hi"] if dy <= 0 else pal["smoke_lo"])

    if mode in ("night_clear", "night_overcast", "night_rain", "dusk_snow"):
        draw_real_moon(c, 26, 24, moon_frac)
        stars = [(15, 16, 0.0), (40, 12, 1.3), (126, 14, 2.4), (150, 22, 3.8), (157, 39, 5.1), (19, 43, 4.2)]
        if mode == "night_clear":
            stars += [(35, 31, 0.8), (94, 15, 2.0), (138, 12, 4.5), (144, 34, 3.1)]
        for sx, sy, sp in stars:
            tw = 0.5 + 0.5 * math.sin(phase + sp)
            if tw > 0.35 and c.get(sx, sy) is None:
                c.px(sx, sy, lerp_col((120, 136, 174), (248, 240, 212), tw))
                if tw > 0.85:
                    c.px(sx - 1, sy, (132, 146, 182))
                    c.px(sx + 1, sy, (132, 146, 182))

    if mode in ("day", "day_rain", "golden", "night_overcast", "night_rain"):
        drift = int(round(math.sin(phase) * 3.0))
        draw_soft_cloud(c, 138 + drift, 24, 9, pal)
        draw_soft_cloud(c, 31 - drift, 36, 6, pal)

    if mode in ("night_rain", "day_rain"):
        for i in range(30):
            seed_x = 18 + int(hash2(i, 1, 909) * 138)
            seed_y = int(hash2(i, 2, 909) * 116)
            ry = (seed_y + frame_idx * 5) % 116 + 8
            rx = seed_x - ((ry - seed_y) // 4)
            if 16 <= rx <= 158 and 10 <= ry <= 122:
                c.px(rx, ry, (136, 174, 222))
                c.px(rx + 1, ry - 1, (86, 118, 168))
        ripples = [(38, 120, 0), (96, 128, 6), (132, 118, 10), (74, 135, 13)]
        for rpx, rpy, offset in ripples:
            age = ((frame_idx + offset) % FRAMES) / FRAMES
            if age < 0.65:
                rad = 1 + int(age * 8)
                for dx in range(-rad, rad + 1):
                    dy = int(round(math.sqrt(max(0, rad * rad - dx * dx)) * 0.35))
                    for sy in (rpy - dy, rpy + dy):
                        if water_y0 + 1 <= sy <= water_y1 - 1:
                            c.blend(rpx + dx, sy, (162, 198, 236), 0.68 * (1.0 - age / 0.65))

    if mode == "dusk_snow":
        for i in range(32):
            sx0 = 18 + int(hash2(i, 3, 616) * 138)
            sy0 = int(hash2(i, 4, 616) * 130)
            sy = (sy0 + frame_idx * 2) % 132 + 8
            sx = int(round(sx0 + math.sin(phase + i) * 2.4))
            if 16 <= sx <= 158 and 8 <= sy <= 142:
                c.px(sx, sy, (238, 246, 255) if i % 2 == 0 else (186, 204, 232))

    return c.to_image()


def write_caption_svgs(out_dir, text):
    safe = escape(text)
    for name, color in (("caption-dark.svg", "#8b949e"), ("caption-light.svg", "#59636e")):
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="352" height="22" viewBox="0 0 352 22">\n'
            f'  <text x="176" y="15" text-anchor="middle" fill="{color}" '
            'font-family="ui-monospace, SFMono-Regular, Menlo, Consolas, monospace" '
            f'font-size="12">{safe}</text>\n'
            "</svg>\n"
        )
        with open(os.path.join(out_dir, name), "w", encoding="utf-8") as fh:
            fh.write(svg)


def build_output(user, out_dir, token=None, mode_override=None):
    os.makedirs(out_dir, exist_ok=True)
    now_utc = datetime.now(timezone.utc)
    now_leiden = now_utc.astimezone(LEIDEN_TZ)

    weather = fetch_leiden_weather()
    commits = fetch_recent_commits(user, token)
    mode = mode_override or choose_mode(weather, now_leiden)
    season = season_for_month(now_leiden.month)
    moon = moon_phase_fraction(now_utc)

    raw_frames = [render_frame(f, mode, season, moon, commits) for f in range(FRAMES)]
    strip = Image.new("RGB", (W * 4, H))
    for i, idx in enumerate((0, 4, 8, 12)):
        strip.paste(raw_frames[idx].convert("RGB"), (i * W, 0))
    pal_img = strip.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)

    p_frames = []
    for fr in raw_frames:
        alpha = fr.getchannel("A")
        q = fr.convert("RGB").quantize(palette=pal_img, dither=Image.Dither.NONE)
        mask = Image.eval(alpha, lambda a: 255 if a < 128 else 0)
        q.paste(255, mask)
        p_frames.append(q)

    gif_path = os.path.join(out_dir, "leiden.gif")
    p_frames[0].save(
        gif_path,
        save_all=True,
        append_images=p_frames[1:],
        duration=FRAME_MS,
        loop=0,
        disposal=2,
        transparency=255,
        optimize=True,
    )

    temp_round = int(round(weather["temp"]))
    label = wmo_label(weather["code"])
    caption = f"leiden, {temp_round}\u00b0c {label}"
    write_caption_svgs(out_dir, caption)

    state = {
        "updated_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "leiden_local": now_leiden.strftime("%Y-%m-%d %H:%M %Z"),
        "mode": mode,
        "season": season,
        "moon_phase": round(moon, 3),
        "weather": weather,
        "commit_levels": commits,
        "caption": caption,
    }
    with open(os.path.join(out_dir, "state.json"), "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2)

    print(f"rendered {gif_path} ({os.path.getsize(gif_path) // 1024} KB) | {caption} | mode={mode} season={season} moon={moon:.2f}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", default=os.environ.get("GITHUB_REPOSITORY_OWNER", "resemq"))
    parser.add_argument("--out", default="dist")
    parser.add_argument("--mode", default=None)
    args = parser.parse_args()
    token = os.environ.get("GITHUB_TOKEN")
    build_output(args.user, args.out, token=token, mode_override=args.mode)


if __name__ == "__main__":
    main()
