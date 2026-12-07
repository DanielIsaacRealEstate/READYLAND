#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""READY LAND BUYERS banner for the COMMAND CENTER (same renderer as the probate puller)."""
import json, os, shutil, sys

os.system("")
try:
    from pyfiglet import Figlet
except Exception:
    Figlet = None
W = shutil.get_terminal_size((110, 30)).columns
R = "\033[0m"


def _rgb(r, g, b, bold=True):
    return "\033[%s38;2;%d;%d;%dm" % ("1;" if bold else "", r, g, b)


def _art(text):
    if Figlet is None:
        return ["  " + text]
    for font in ("ansi_shadow", "slant", "standard", "small"):
        try:
            a = [l for l in Figlet(font=font, width=max(80, W)).renderText(text).rstrip("\n").split("\n") if l.strip()]
            if a and max(len(l) for l in a) <= W - 4:
                return a
        except Exception:
            continue
    return ["  " + text]


def main(sub=""):
    pad = "  "
    bar = _rgb(0, 160, 90, False) + pad + ("=" * min(W - 4, 76)) + R
    print()
    print(bar)
    art = _art("READY LAND BUYERS")
    n = max(1, len(art) - 1)
    for i, ln in enumerate(art):
        t = i / n
        print(pad + _rgb(int(150 - 150 * t), int(255 - 115 * t), int(180 - 110 * t)) + ln + R)
    print(_rgb(0, 210, 130, False) + pad + "C O M M A N D   C E N T E R" + R
          + _rgb(0, 120, 70, False) + "     deterministic lead pullers  |  every document per lead" + R)
    if sub:
        print(_rgb(150, 255, 180) + pad + sub + R)
    print(bar)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    main(sys.argv[1] if len(sys.argv) > 1 else "")
