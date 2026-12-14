#!/usr/bin/env python3
"""Measure the moves in a spotting sheet, so a sound can be shaped and placed like the move it belongs to.

  python motion.py work/spots.json                 # fills start / peak / end / pan / area for every spot
  python motion.py VIDEO.mp4 --at 2.2 --span 0.8   # one look, with the per-frame curve
  python motion.py --selftest

For each spot it reads every real frame around `t` and writes:
  start, peak, end   when the move begins, is fastest, and comes to rest (seconds)
  pan                -0.6..0.6 from where on screen it happens (kept narrow: phones are nearly mono)
  area               share of the picture that moves (0..1): how big the sound may be
A spot with "box": [x, y, w, h] (0..1 of the frame) is measured inside that box only: use it when two things move
at once. `still: true` means nothing moves there: look at the frames again, the time is probably wrong.
"""
import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

W = 320


def curve(video, t0, t1, box=None):
    """(times, energy, x centre, area) per frame between t0 and t1; energy = light that really changed since the last frame (grain is ignored)"""
    cap = cv2.VideoCapture(str(video))
    if not cap.isOpened():
        sys.exit(f"cannot open {video}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    first = max(0, int(round(t0 * fps)) - 1)
    cap.set(cv2.CAP_PROP_POS_FRAMES, first)
    prev, rows, i = None, [], first
    while i / fps <= t1:
        ok, f = cap.read()
        if not ok:
            break
        h, w = f.shape[:2]
        if box:
            x, y, bw, bh = box
            f = f[int(y * h):max(int(y * h) + 2, int((y + bh) * h)), int(x * w):max(int(x * w) + 2, int((x + bw) * w))]
        f = cv2.resize(f, (W, max(2, int(W * f.shape[0] / f.shape[1])))).astype(np.float32)
        if prev is not None:
            d = np.abs(f - prev).max(axis=2)            # max over colours: a hue change counts too
            m = d > 14
            xs = np.nonzero(m)[1]
            cx = xs.mean() / W if len(xs) else 0.5
            if box:
                cx = box[0] + cx * box[2]
            rows.append((i / fps, float((d * m).mean()), float(cx), float(m.mean())))
        prev, i = f, i + 1
    cap.release()
    return fps, np.array(rows).reshape(-1, 4)


def measure(video, t, span=0.8, box=None):
    fps, r = curve(video, t - span, t + span, box)
    if len(r) < 3:
        return {"still": True}
    e, off = r[:, 1].copy(), np.abs(r[:, 0] - t)
    side = np.maximum(np.r_[0, e[:-1]], np.r_[e[1:], 0])
    cut = (r[:, 3] > .35) & (e > 4 * side) & (off > 1.6 / fps)
    e[cut] = side[cut]                                    # a hard cut next door is not the move this spot means
    floor = np.percentile(e, 5)
    near = np.where(off <= 0.2, e * np.exp(-(off / 0.15) ** 2), -1)     # the strongest move close to t
    k = int(np.argmax(near))
    if near[k] <= 0 or e[k] < 0.004:
        return {"still": True}
    lim = floor + 0.12 * (e[k] - floor)
    a = b = k
    gap = max(1, int(round(0.05 * fps)))                  # animation on twos holds frames: do not stop at one quiet frame
    while a > 0 and e[max(0, a - gap):a].max() > lim:
        a -= 1
    while b < len(e) - 1 and e[b + 1:b + 1 + gap].max() > lim:
        b += 1
    seg = r[a:b + 1]
    cx = float(np.average(seg[:, 2], weights=seg[:, 1] + 1e-6))
    return {"start": round(float(r[a, 0]) - 1 / fps, 3), "peak": round(float(r[k, 0]), 3),
            "end": round(float(r[b, 0]), 3), "pan": round(max(-0.6, min(0.6, (cx - 0.5) * 1.2)), 2),
            "area": round(float(seg[:, 3].max()), 3), "still": False}


def selftest():
    import tempfile
    p = str(Path(tempfile.mkdtemp()) / "t.mp4")
    vw = cv2.VideoWriter(p, cv2.VideoWriter_fourcc(*"mp4v"), 30, (640, 360))
    for i in range(60):                                   # a box crosses the right half between 0.67 s and 1.17 s
        f = np.zeros((360, 640, 3), np.uint8)
        x = 340 + int(200 * min(1, max(0, (i - 20) / 15)))
        cv2.rectangle(f, (x, 120), (x + 60, 240), (255, 255, 255), -1)
        vw.write(f)
    vw.release()
    m = measure(p, 0.9)
    assert abs(m["start"] - 0.67) < 0.08 and abs(m["end"] - 1.17) < 0.08, m
    assert m["pan"] > 0.1, m
    assert measure(p, 1.75, 0.2)["still"], "a still stretch must read as still"
    print("motion selftest ok", m)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src", nargs="?")
    ap.add_argument("--at", type=float)
    ap.add_argument("--span", type=float, default=0.8)
    ap.add_argument("--box", type=lambda s: [float(v) for v in s.split(",")])
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if not a.src:
        ap.error("give a spotting sheet or a video")
    if a.at is not None:
        _, r = curve(a.src, a.at - a.span, a.at + a.span, a.box)
        top = max(r[:, 1].max(), 1e-6) if len(r) else 1
        for t, e, cx, ar in r:
            print(f"{t:7.3f}  x={cx:.2f}  area={ar:.2f}  {'#' * int(40 * e / top)}")
        print(measure(a.src, a.at, a.span, a.box))
        return
    sheet = json.loads(Path(a.src).read_text(encoding="utf-8-sig"))
    for s in sheet["spots"]:
        if not s.get("sound"):
            continue
        s["move"] = measure(sheet["video"], s["t"], s.get("span", a.span), s.get("box"))
        m = s["move"]
        print(f"{s['t']:7.2f}  " + ("STILL: check the time" if m["still"] else
              f"{m['start']:.2f} > {m['peak']:.2f} > {m['end']:.2f}  pan {m['pan']:+.2f}  area {m['area']:.2f}")
              + f"  {s.get('see', '')[:60]}")
    Path(a.src).write_text(json.dumps(sheet, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
