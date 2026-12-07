#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""banner_probate.py -- the READY LAND BUYERS banner for the Lee County probate puller.

Same renderer as the Florida records puller (pyfiglet `ansi_shadow` with a 24-bit
green gradient), so the two products read as one. Only the subtitle lines differ.

Drawn in Python rather than PowerShell because PS 5.1 cannot do truecolor.
"""
import os
import shutil
import sys

os.system("")  # enable ANSI/VT processing on Windows consoles
try:
    from pyfiglet import Figlet
except Exception:
    Figlet = None

W = shutil.get_terminal_size((110, 30)).columns
R = "\033[0m"


def _rgb(r, g, b, bold=True):
    return "\033[%s38;2;%d;%d;%dm" % ("1;" if bold else "", r, g, b)


def _grad_lines(lines, top=(150, 255, 180), bot=(0, 140, 70)):
    n = max(1, len(lines) - 1)
    out = []
    for i, ln in enumerate(lines):
        r = int(top[0] + (bot[0] - top[0]) * i / n)
        g = int(top[1] + (bot[1] - top[1]) * i / n)
        b = int(top[2] + (bot[2] - top[2]) * i / n)
        out.append(_rgb(r, g, b) + ln + R)
    return out


def _art(text):
    if Figlet is None:
        return ["  " + text]
    for font in ("ansi_shadow", "slant", "standard", "small"):
        try:
            a = Figlet(font=font, width=max(80, W)).renderText(text).rstrip("\n").split("\n")
            a = [l for l in a if l.strip()]
            if a and max(len(l) for l in a) <= W - 4:
                return a
        except Exception:
            continue
    return ["  " + text]


def main(range_txt=""):
    pad = "  "
    bar = _rgb(0, 160, 90, False) + pad + ("=" * min(W - 4, 66)) + R
    print()
    print(bar)
    print()
    for ln in _grad_lines(_art("READY LAND BUYERS")):
        print(pad + ln)
    print()
    print(_rgb(0, 210, 130, False) + pad + "D A N I E L   I S A A C   A I" + R
          + _rgb(0, 120, 70, False) + "     Lee County Probate" + R)
    print(_rgb(0, 160, 90, False) + pad + ("-" * min(W - 4, 66)) + R)
    print(_rgb(150, 255, 180) + pad + "LEE PROBATE" + R
          + _rgb(0, 120, 70, False)
          + "   |   status FILED only   |   every document per lead" + R)
    if range_txt:
        print(_rgb(0, 120, 70, False) + pad + range_txt + R)
    print(bar)
    print()


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    main(sys.argv[1] if len(sys.argv) > 1 else "")
