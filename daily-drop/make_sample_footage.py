#!/usr/bin/env python3
"""Makes a pretend memory card (sample_card/) so you can try Daily Drop without real footage.

Each clip alternates a tone (stands in for you talking) with silence (stands in for hands-on work).
"""
import os
import subprocess
import sys
import time
from pathlib import Path

card = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "sample_card") / "DCIM" / "100HAIR"
card.mkdir(parents=True, exist_ok=True)
# (clip number, length in seconds, talk seconds out of every cycle, cycle length)
for n, length, talk, cycle in [(9835, 40, 6, 20), (9836, 55, 5, 30), (9837, 30, 8, 16), (9838, 70, 4, 34)]:
    out = card / f"C{n}.MP4"
    audio = f"aevalsrc='0.4*sin(2*PI*(180+40*sin(7*t))*t)*lt(mod(t,{cycle}),{talk})':s=44100:d={length}"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc2=s=1280x720:r=30:d={length}", "-f", "lavfi", "-i", audio, "-c:v", "libx264",
                    "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(out)], check=True)
    stamp = time.mktime((2022, 11, 18 + n % 3, 14, n % 60, 0, 0, 0, -1))   # filmed Nov 18-20, 2022
    os.utime(out, (stamp, stamp))
    print("made", out)
print(f"\nIn Find footage use:\n  Card or folder: {card.parents[1]}\n  Looking for: hair tutorial\n  Filmed: 2022-11-18 to 2022-11-20")
