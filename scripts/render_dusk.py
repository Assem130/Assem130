"""A perpetual Leiden dusk. One animation cycle is 96 logical frames."""

import itertools
import json
import math
import random
from pathlib import Path

import render_leiden as leiden
from PIL import Image, ImageDraw

FRAMES = 96
FOLIAGE = {
    "winter": ["#11152c", "#141832", "#101327", "#1c1e3c"],
    "spring": ["#14172e", "#241e40", "#131528", "#39294b"],
    "summer": ["#10182d", "#102638", "#0d1426", "#183342"],
    "autumn": ["#191427", "#2d1b32", "#141327", "#45233a"],
}
W, H = 460, 160


def rgb(s):
    return tuple(bytes.fromhex(s))


def mix(a, b, t):
    return tuple(int(i * (1 - t) + j * t) for i, j in zip(a, b))


def ramp(rows, y):
    for (i, c), (j, d) in itertools.pairwise(rows):
        if i <= y <= j:
            return mix(rgb(c), rgb(d), (y - i) / (j - i))


C = {
    "x": "#121126",
    "d": "#291b31",
    "e": "#614043",
    "s": "#ac5830",
    "j": "#ea8d30",
    "y": "#ffce67",
    "t": "#fff0bb",
    "b": "#343047",
    "h": "#ca7d55",
}


def watcher(p, x, y):
    rows = [
        "....eee....",
        "...exxxx...",
        "..exxxxxd..",
        "..dxxxxxx..",
        "...dxxxxh..",
        "...sdxxdh..",
        "..yyyyjj...",
        ".yjjsjjss..",
        ".yjjjsjsjd.",
        ".yjssssdjs.",
        "sjssjsdsjy.",
        "sjssssdsjd.",
        "dsjsssssd..",
        ".sjjssssd..",
        ".ddxxxxdd..",
        "..bxxxxb...",
        "..bxddxb...",
        "..bx..bx...",
        "..bx..bx...",
        "..xx..xx...",
        "..xx..xx...",
        "..xxd.xxd..",
    ]
    for j, row in enumerate(rows):
        for i, k in enumerate(row):
            if k != ".":
                p.point((x + i - 5, y - len(rows) + j), C[k])


def scene(f, state, houses):
    weather = state["weather"]
    season = state["season"]
    kind = weather_kind(weather)

    phase = math.tau * f / FRAMES
    gen = random.Random(44)
    r = gen.randint
    pick = gen.choice
    frame = Image.new("RGB", (W, H))
    pen = ImageDraw.Draw(frame)

    def line(x, y, a, b, c):
        pen.line((x, y, a, b), c)

    def box(x, y, a, b, c):
        pen.rectangle((x, y, a, b), c)

    def dot(x, y, c):
        pen.point((x, y), c)

    def disc(x, y, s, c):
        pen.ellipse((x - s, y - s, x + s, y + s), c)

    def poly(ps, c):
        pen.polygon(ps, c)

    sky = [
        (0, "101734"),
        (29, "373973"),
        (54, "805fa3"),
        (70, "df838d"),
        (84, "ffb87b"),
        (101, "ffe29c"),
    ]
    for y in range(102):
        line(0, y, W, y, ramp(sky, y))
    for k in range(148):
        x, y = r(0, W), r(0, 55)
        if math.hypot(x - 142, y - 28) < 12:
            continue
        t = 0.56 + 0.32 * math.sin(phase + k)
        if kind != "clear":
            t *= 0.63
        if kind == "cloud" and k % 5:
            continue
        col = mix(ramp(sky, y), (255, 246, 210), t)
        dot(x, y, col)
        if k % 26 == 0:
            line(x - 1, y, x + 1, y, col)
            line(x, y - 1, x, y + 1, col)
            dot(x, y, "#ffffff")
    draw_moon(frame, state["moon_phase"])
    for x, y, w in [
        (28, 39, 50),
        (66, 47, 45),
        (202, 29, 39),
        (387, 35, 80),
        (421, 42, 68),
        (171, 62, 39),
        (6, 61, 73),
        (120, 72, 35),
        (223, 52, 30),
        (339, 64, 76),
    ]:
        for i in range(13):
            xx = x + r(-w, w)
            yy = y + r(-3, 4)
            dx = r(3, 22)
            line(
                xx,
                yy,
                xx + dx,
                yy,
                mix(ramp(sky, yy), (255, 161, 155), r(14, 48) / 100),
            )
    clouds(frame, phase, weather, kind)
    for x, y in [(175, 44), (184, 40), (191, 43), (206, 53)]:
        lift = round(math.sin(phase * 2 + x) * 1.3)
        line(x - 2, y - lift, x, y + 1, "#2c214f")
        line(x, y + 1, x + 2, y - lift, "#2c214f")
    # Layers of stepped gables
    for i, base in enumerate([99, 101, 103]):
        x = -8
        while x < W:
            w = r(10, 19)
            y = r(72 + i * 6, 88 + i * 3)
            c = pick(
                [
                    ["#895879", "#955973", "#aa667e"],
                    ["#4d4369", "#494164", "#5c466b"],
                    ["#25294b", "#202747", "#332d50"],
                ][i]
            )
            box(x, y, x + w, base, c)
            h = r(3, 13)
            if r(0, 1):
                poly([(x, y), (x + w // 2, y - h), (x + w, y)], c)
            else:
                for m in range(3):
                    box(x + 2 * m + 1, y - m * 3, x + w - 2 * m - 1, y - m * 3 + 3, c)
            if r(0, 2):
                box(x + 2, y - 6, x + 3, y, c)
            for a in range(x + 2, x + w - 1, 4):
                for b in range(y + 3, base - 2, 5):
                    if r(0, 4) == 1:
                        line(a, b, a, b + 1, pick(["#ffbe78", "#df826e", "#be7582"]))
            x += w + 1
    # distant clock tower
    navy = "#403562"
    box(206, 65, 215, 95, navy)
    box(205, 68, 216, 69, navy)
    box(208, 58, 213, 66, navy)
    poly([(206, 59), (211, 46), (215, 59)], navy)
    line(211, 43, 211, 50, navy)
    dot(211, 43, "#ffde9b")
    disc(211, 73, 2, "#fcc483")
    dot(211, 73, navy)
    # De Valk
    mill = "#252044"
    poly([(72, 95), (79, 56), (90, 56), (97, 95)], mill)
    disc(84, 56, 6, mill)
    box(70, 73, 98, 75, mill)
    line(70, 69, 98, 69, mill)
    for i in range(71, 99, 4):
        line(i, 69, i, 73, mill)
    box(82, 78, 84, 81, "#ffc980")
    line(82, 64, 82, 66, "#ff9b64")
    for i in range(4):
        angle = math.radians(33) + i * math.pi / 2 + phase / 4

        def sail(t, k=0, angle=angle):
            return (
                round(84 + t * math.cos(angle) - k * math.sin(angle)),
                round(56 + t * math.sin(angle) + k * math.cos(angle)),
            )

        pen.line([sail(0), sail(29)], mill, 2)
        pen.line([sail(9, 4), sail(29, 4)], mill)
        for j in range(9, 30, 3):
            pen.line([sail(j), sail(j, 4)], mill)
    disc(84, 56, 2, "#efaa75")

    # A single shooting star in the gap between the sails and the clock tower.
    if kind == "clear" and 49 <= f <= 65:
        for i in range(24):
            xx = 214 - (f - 49) * 4 + i
            yy = 5 + (f - 49) * 2 - i // 2
            if yy >= 0:
                strength = (1 - i / 24) ** 2 * math.sin((f - 49) * math.pi / 16)
                dot(xx, yy, mix(frame.getpixel((xx, yy)), (255, 244, 198), strength))

    if kind == "fog":
        mist(frame, phase)
    # Bridge and lamps
    for x in range(249):
        y = 96 - round(8 * math.sin(x / 232 * math.pi))
        line(x, y, x, 106, "#151931")
        dot(x, y - 1, "#a47782")
        dot(x, y - 6, "#27203b")
        if x % 5 == 0:
            line(x, y - 6, x, y, "#252341")
    for x in [36, 102, 168]:
        pen.ellipse((x - 26, 95, x + 26, 115), "#ab6268")
        pen.ellipse((x - 26, 96, x + 26, 116), "#191d39")
        pen.ellipse((x - 24, 97, x + 24, 115), "#61496a")
        line(x - 13, 102, x + 13, 102, "#e89370")
        for xx in (x - 31, x + 32):
            line(xx, 74, xx, 98, "#181831")
            box(xx - 1, 73, xx + 1, 76, "#ffc170")
            line(xx - 2, 72, xx + 2, 72, "#211832")
    # Quay and twin houses from the original diorama.
    box(213, 101, W, 112, "#24223c")
    line(213, 101, W, 101, "#ac8c88")
    for y in range(102, 113):
        for x in range(213, W):
            dot(x, y, pick(["#454356", "#393645", "#373748"]) if y < 111 else "#192239")
    for x in range(217, W, 5):
        line(x, 96, x, 101, "#11152f")
    line(213, 96, W, 96, "#13162c")
    frame.paste(houses, (216, 0), houses)
    watcher(pen, 145, 88)
    # Water. Reflect the skyline in broken strokes.
    for y in range(106, H):
        for x in range(W):
            top = 113 if x >= 213 else 106
            if y < top:
                continue
            depth = y - top
            z = depth / 54
            s = math.sin(y * 2.7 + phase + x * 0.14) + 0.8 * math.sin(
                y * 13 - phase * 2 + x * 0.05
            )
            sx = max(0, min(W - 1, x + int(s * (1.3 + z * 4))))
            sy = top - 1 - int(depth * (1.4 + z * 0.48) + abs(s * 2))
            col = frame.getpixel((sx, sy))
            base = mix((43, 42, 82), (10, 15, 37), z)
            a = 0.8 if col[0] > 165 else 0.42
            c = mix(base, col, a * (1 - z * 0.6))
            if (
                any(
                    abs(x - k + s * 2) < 2 + z * 4
                    for k in [5, 68, 134, 200, 244, 270, 314, 381, 420]
                )
                and s > 0.34
            ):
                c = mix(c, (255, 172, 78), min(1, s * 0.69) * (1 - z * 0.7))
            dot(x, y, c)
    for i in range(340):
        y = r(114, H)
        x = r(0, W) + round(2 * math.sin(phase + i))
        line(
            x,
            y,
            x + r(0, 6),
            y,
            pick(["#191c39", "#212447", "#363967", "#4d486c", "#10152e"]),
        )
    # Last boat home
    x = 156 + round(15 * math.sin(phase))
    y = 128 + round(math.sin(phase * 2))
    poly([(x - 7, y), (x + 7, y), (x + 4, y + 3), (x - 3, y + 3)], "#fff0d3")
    poly([(x - 4, y), (x + 1, y - 5), (x + 4, y)], "#fffced")
    line(x + 1, y - 3, x + 4, y, "#db9472")
    line(x - 4, y + 5, x + 6, y + 5, "#b88876")
    # foliage framing
    for side in (0, 1):
        for k in range(90):
            x = r(-5, 48)
            y = r(0, 100)
            if x > 35 - y * 0.42 and y < 69:
                continue
            if y >= 69:
                x = x // 2
            x = W - 1 - x if side else x
            disc(x, y, r(2, 10), pick(FOLIAGE[season]))
        for j in range(9):
            x = r(-8, 24)
            x = W - 1 - x if side else x
            line(x, 4, x + r(-9, 8), 107, "#11152a")
    for x in (11, 31, 423, 447):
        box(x - 2, 127, x + 2, H, "#0c1024")
        line(x - 2, 127, x + 2, 127, "#6b5770")
    precipitation(frame, f, kind, weather["code"])
    return frame


def weather_kind(weather):
    label = leiden.wmo_label(weather["code"])
    if label == "snow":
        return "snow"
    if label in ("drizzle", "showers", "rain", "storm") or weather["precip"] >= 0.2:
        return "rain"
    if label == "fog":
        return "fog"
    if label == "overcast" or weather["cloud"] > 45:
        return "cloud"
    return "clear"


def draw_moon(im, fraction):
    # Project the terminator onto the disc. In Leiden the waxing limb is on the right.
    cosine = math.cos(math.tau * fraction)
    side = 1 if fraction < 0.5 else -1
    light = (1 - cosine) / 2
    if light < 0.005:
        return
    px = im.load()
    for y in range(-24, 25):
        for x in range(-24, 25):
            distance = math.hypot(x, y)
            if distance > 24:
                continue
            base = px[142 + x, 28 + y]
            if distance <= 10.25:
                edge = math.sqrt(10.25**2 - y * y)
                # Round the edge, so a very fine crescent still resolves at 2x.
                if side * x >= edge * cosine - 0.3:
                    color = (255, 236, 182) if distance < 9.5 else (249, 222, 175)
                else:
                    color = mix(base, (31, 35, 78), 0.18)
            else:
                color = mix(
                    base,
                    (255, 181, 125),
                    (0.07 + 0.12 * light) * ((24 - distance) / 14) ** 2,
                )
            px[142 + x, 28 + y] = color


def cloud_bank(im, phase, cover):
    """Three depths of rainless cloud, lit from below by the last strip of daylight."""
    weight = max(0, min(1, (cover - 45) / 55))
    pen = ImageDraw.Draw(im, "RGBA")
    # Keep a break over the river. Each tuple defines an anchor, a half-width and depth.
    layers = [
        (
            [
                (43, 54, 55, 7),
                (147, 49, 32, 5),
                (245, 54, 43, 9),
                (367, 57, 30, 4),
                (440, 49, 38, 6),
            ],
            ("#695185", "#845d91", "#b26d94", "#ff9c91"),
            0.70,
            2,
        ),
        (
            [
                (5, 30, 55, 21),
                (88, 39, 22, 6),
                (190, 26, 28, 8),
                (235, 23, 36, 15),
                (332, 35, 29, 8),
                (430, 34, 68, 17),
            ],
            ("#302b59", "#514076", "#855e91", "#e88b9c"),
            0.93,
            4,
        ),
        (
            [
                (2, 7, 48, 25),
                (64, 7, 36, 23),
                (111, -2, 37, 17),
                (178, -2, 39, 19),
                (229, 3, 52, 18),
                (295, -1, 59, 14),
                (367, 3, 45, 22),
                (455, 5, 66, 30),
            ],
            ("#1b1e44", "#292c59", "#3f3c6b", "#7c6093"),
            0.99,
            6,
        ),
    ]
    for depth, (anchors, colors, opacity, travel) in enumerate(layers):
        rng = random.Random(822 + depth)
        alpha = round(255 * opacity * (0.56 + 0.44 * weight))
        shades = [(*rgb(c[1:]), alpha) for c in colors]
        top = [99] * W
        bottom = [-100] * W
        for n, (x, y, w, h) in enumerate(anchors):
            x += round(travel * math.sin(phase + depth * 1.6 + n * 0.3))
            w *= 0.65 + 0.35 * weight
            h *= 0.65 + 0.35 * weight
            for i in range(19):
                u = rng.uniform(-1, 1)
                cx = x + u * w * 0.94
                cy = y + rng.uniform(-0.22, 0.25) * h
                ry = max(1, h * (1 - abs(u) ** 1.6) ** 0.6 * rng.uniform(0.34, 1.25))
                rx = rng.uniform(0.76, 1.68) * ry + 2
                for xx in range(max(0, math.ceil(cx - rx)), min(W, int(cx + rx) + 1)):
                    dy = ry * math.sqrt(max(0, 1 - ((xx - cx) / rx) ** 2))
                    top[xx] = min(top[xx], round(cy - dy))
                    bottom[xx] = max(bottom[xx], round(cy + dy * 0.72))
        for x, (a, b) in enumerate(zip(top, bottom)):
            if b < 0 or a > b:
                continue
            if depth == 2:
                a = min(a, 0)
            d = round(
                1.5 * math.sin(x * 0.17) + math.sin(x * 0.32) + 0.5 * math.sin(x * 0.7)
            )
            for y in range(max(0, a), b + 1):
                edge = b - y
                if edge == 0 and d >= 0:
                    ink = 3
                elif edge <= 1 + depth + d // 2:
                    ink = 2
                elif edge <= 3 + depth * 2 + d + round(2 * math.cos(x * 0.095 + phase)):
                    ink = 1
                else:
                    ink = 0
                pen.point((x, y), shades[ink])
        for i in range(100):
            x = rng.randrange(W)
            alt = bottom[x] - rng.randint(2, 12)
            color = shades[rng.choice([0, 0, 1, 2])]
            length = rng.randint(1, 11)
            if alt > 0 and top[x] < alt and (x - 142) ** 2 + (alt - 28) ** 2 > 18**2:
                pen.line((x, alt, x + length, alt), color[:3] + (105,))
        for i in range(49):
            x = rng.randrange(W)
            y = bottom[x] + rng.randint(1, 3)
            length = rng.randint(1, 9)
            color = shades[rng.choice([1, 2, 2, 3])]
            if y > 0 and (x - 142) ** 2 + (y - 28) ** 2 > 16**2:
                pen.line((x, y, x + length, y), color)


def clouds(im, phase, weather, kind):
    if kind == "cloud":
        cloud_bank(im, phase, weather["cloud"])
        return
    if kind == "clear":
        return
    pen = ImageDraw.Draw(im, "RGBA")
    strength = max(weather["cloud"] / 100, 0.5)
    # Wisps catch the sunset on their lower edges. Leave the warm horizon open.
    rng = random.Random(7)
    for i, (cx, cy, width) in enumerate(
        [(48, 25, 57), (214, 18, 40), (389, 35, 78), (125, 49, 42), (340, 14, 47)]
    ):
        cx += round(5 * math.sin(phase + i))
        for _ in range(24):
            x = cx + rng.randint(-width, width)
            y = cy + rng.randint(-5, 5)
            right = x + rng.randint(8, 36)
            pen.rectangle((x, y, right, y + 1), (47, 42, 84, round(60 * strength)))
            if y > cy + 1:
                pen.line(
                    (x, y + 2, right - 5, y + 2), (239, 154, 162, round(62 * strength))
                )


def mist(im, phase):
    pen = ImageDraw.Draw(im, "RGBA")
    for y in range(36, 105):
        opacity = round(124 * max(0, 1 - abs(y - 81) / 45))
        pen.line((0, y, W, y), (196, 168, 204, opacity))
    for j in range(18):
        x = (j * 83) % W + round(7 * math.sin(phase + j))
        y = 64 + (j * 13) % 26
        pen.line((x - 40, y, x + 30, y), (255, 222, 215, 48))


def precipitation(im, f, kind, code):
    if kind not in ("rain", "snow"):
        return
    rng = random.Random(137)
    pen = ImageDraw.Draw(im, "RGBA")
    t = f / FRAMES
    if kind == "snow":
        for i in range(105):
            x = rng.randrange(W) + round(4 * math.sin(math.tau * t + i))
            y = (rng.randrange(H) + int(H * t * (1 + i % 2))) % H
            pen.line((x, y, x + int(i % 6 == 0), y), (242, 237, 255, 140 + i % 110))
        return
    heavy = code in (65, 67, 82, 95, 96, 99)
    drizzle = code in (51, 53, 56)
    count = 160 if heavy else 54 if drizzle else 96
    for i in range(count):
        y = (rng.randrange(H) + int(H * t * (3 + i % 2))) % H
        x = (rng.randrange(W) - y // 4) % W
        length = 4 if heavy else 1 if drizzle else 2
        pen.line((x, y, x + 1, y - length), (174, 189, 237, 75 if drizzle else 100))
    for i in range(count // 5):
        age = (f + i * 7) % 24
        x, y = rng.randrange(24, W - 24), rng.randrange(115, 156)
        if age < 15:
            r = 1 + age // 3
            pen.ellipse(
                (x - r, y - 1, x + r, y + 1), outline=(205, 194, 228, 147 - age * 9)
            )


def facade(index, state):
    # Keep the original brickwork, moving tree, smoke and 11 contribution windows.
    # Crop the transparent diorama above its waterline, excluding the old sky.
    layer = leiden.render_frame(
        index, "night_clear", state["season"], 0, state["commit_levels"]
    ).crop((0, 0, leiden.W, 113))
    layer.paste((0, 0, 0, 0), (0, 0, 38, 45))
    layer.paste((0, 0, 0, 0), (124, 0, leiden.W, 45))
    if weather_kind(state["weather"]) == "snow":
        pen = ImageDraw.Draw(layer)
        for x, y, w in [
            (46, 25, 6),
            (61, 20, 7),
            (56, 26, 17),
            (51, 33, 27),
            (46, 39, 37),
            (104, 30, 7),
            (98, 37, 19),
            (94, 41, 27),
        ]:
            pen.line((x, y, x + w, y), "#e2daf1")
    return layer


def render(folder):
    state = json.loads((folder / "state.json").read_text())
    layers = [facade(i, state) for i in range(leiden.FRAMES)]

    def frame(i):
        layer = layers[i * len(layers) // FRAMES]
        return scene(i, state, layer).resize((2 * W, 2 * H), Image.Resampling.NEAREST)

    still = frame(0)
    still.save(folder / "quiet.png")
    still.save(
        folder / "quiet.gif",
        save_all=True,
        append_images=(frame(i) for i in range(1, FRAMES)),
        duration=110,
        loop=0,
    )
    print(
        f"Dusk: {weather_kind(state['weather'])}, {state['season']}, moon phase {state['moon_phase']:.3f}"
    )


if __name__ == "__main__":
    render(Path("dist"))
