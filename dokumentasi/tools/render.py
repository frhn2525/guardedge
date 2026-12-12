#!/usr/bin/env python3
"""Render log dari snap.sh menjadi PNG bergaya jendela terminal.

Usage: render.py [id ...]   (tanpa argumen: render semua log)
"""
import re
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

DOC = Path(__file__).resolve().parent.parent
LOGS, SHOTS = DOC / "logs", DOC / "screenshots"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
SIZE, PAD, BAR = 15, 18, 34
MAX_COLS, MAX_LINES = 210, 70
BG, BAR_BG, FG = (30, 30, 30), (50, 50, 52), (220, 220, 220)
PROMPT_FG, CMD_FG, TITLE_FG = (110, 200, 120), (255, 255, 255), (190, 190, 190)
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def wrap(line):
    line = ANSI.sub("", line.replace("\t", "    ").rstrip("\r\n"))
    return [line[i:i + MAX_COLS] for i in range(0, len(line), MAX_COLS)] or [""]


def render(log):
    raw = log.read_text(errors="replace").splitlines()
    title = raw[0].removeprefix("#title: ")
    prompt = raw[1].removeprefix("#prompt: ")
    cmd = raw[2].removeprefix("$ ")
    body = [w for line in raw[3:] for w in wrap(line)]
    if len(body) > MAX_LINES:
        cut = len(body) - MAX_LINES
        body = body[:MAX_LINES // 2] + [f"... ({cut} baris dipotong) ..."] + body[-MAX_LINES // 2:]
    cmd_lines = wrap(f"{prompt} {cmd}")

    font = ImageFont.truetype(FONT, SIZE)
    bold = ImageFont.truetype(FONT_BOLD, SIZE)
    cw = font.getlength("M")
    lh = int(SIZE * 1.45)
    cols = max(len(s) for s in cmd_lines + body + [" " * 60])
    w = int(cols * cw) + PAD * 2
    h = BAR + PAD * 2 + lh * (len(cmd_lines) + len(body))

    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w, BAR], fill=BAR_BG)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([14 + i * 22, 11, 26 + i * 22, 23], fill=c)
    d.text(((w - font.getlength(title)) / 2, 8), title, font=font, fill=TITLE_FG)

    y = BAR + PAD
    for i, s in enumerate(cmd_lines):
        if i == 0:
            d.text((PAD, y), prompt, font=bold, fill=PROMPT_FG)
            d.text((PAD + cw * (len(prompt) + 1), y), s[len(prompt) + 1:], font=bold, fill=CMD_FG)
        else:
            d.text((PAD, y), s, font=bold, fill=CMD_FG)
        y += lh
    for s in body:
        d.text((PAD, y), s, font=font, fill=FG)
        y += lh

    SHOTS.mkdir(exist_ok=True)
    out = SHOTS / f"{log.stem}.png"
    img.save(out)
    return out


if __name__ == "__main__":
    ids = sys.argv[1:]
    logs = [LOGS / f"{i}.txt" for i in ids] if ids else sorted(LOGS.glob("*.txt"))
    for log in logs:
        print(render(log))
