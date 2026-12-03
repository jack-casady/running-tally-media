#!/usr/bin/env python3
"""Check a Grok talking clip of Tally before it goes in a Reel.

Usage: python3 -I grok/check_clip.py <clip.mp4> [--sheet out.jpg]
Needs: pip install opencv-python-headless numpy (and ffmpeg).

Reports, and prints as JSON on the last line:
  speech      where she speaks, as [start, end] seconds (from the audio)
  lip_sync    how far her voice trails (+) or leads (-) her mouth, in ms, and how well they match (0 to 1)
  pitch_hz    the median pitch of her voice (Ara sat at about 225 Hz in the December 3, 2026 tests)
  sheet       a contact sheet of six frames, to compare her face against grok/refs/anchor.jpg
Exit code 0 when the clip passes, 2 when it does not, with the reasons.

Why: in the first intro made for Mark (December 3, 2026) she said "Hi Mark, it's Tally"
while her mouth stayed closed for two seconds. This catches that before posting.
"""
import json
import os
import re
import subprocess
import sys

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
CASCADE = os.path.join(HERE, "haarcascade_frontalface_default.xml")

MAX_LAG_MS = 125      # about three frames
MIN_MATCH = 0.5
MAX_SPEECH_START = 1.5
PITCH_RANGE = (180, 270)


def speech_segments(path):
    out = subprocess.run(["ffmpeg", "-i", path, "-af", "silencedetect=n=-40dB:d=0.25", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                               capture_output=True, text=True).stdout.strip())
    starts = [float(x) for x in re.findall(r"silence_start: ([0-9.]+)", out)]
    ends = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", out)]
    segs, t = [], 0.0
    silences = list(zip(starts, ends + [dur] * (len(starts) - len(ends))))
    for s, e in silences:
        if s - t > 0.15:
            segs.append([round(t, 2), round(s, 2)])
        t = e
    if dur - t > 0.15:
        segs.append([round(t, 2), round(dur, 2)])
    return segs, dur


def audio(path, sr=16000):
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", path, "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
                         capture_output=True).stdout
    return np.frombuffer(raw, np.int16).astype(float), sr


def pitch(a, sr):
    a = a / max(1.0, np.abs(a).max())
    fr, hop, vals = int(0.04 * sr), int(0.01 * sr), []
    for i in range(0, len(a) - fr, hop):
        s = a[i:i + fr] * np.hanning(fr)
        if np.sqrt((s ** 2).mean()) < 0.03:
            continue
        ac = np.correlate(s, s, "full")[fr - 1:]
        ac /= ac[0] + 1e-9
        lo, hi = int(sr / 400), int(sr / 70)
        k = lo + int(np.argmax(ac[lo:hi]))
        if ac[k] > 0.45:
            vals.append(sr / k)
    return float(np.median(vals)) if vals else 0.0


def lip_sync(path, a, sr):
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS) or 24
    frames = []
    ok, fr = cap.read()
    while ok:
        frames.append(cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY))
        ok, fr = cap.read()
    casc = cv2.CascadeClassifier(CASCADE)
    box = None
    for g in frames[:12]:
        faces = casc.detectMultiScale(g, 1.1, 5, minSize=(g.shape[1] // 8, g.shape[1] // 8))
        if len(faces):
            box = tuple(int(v) for v in max(faces, key=lambda f: f[2] * f[3]))
            break
    if box is None:
        return None, None, fps, "no face found in the first frames"
    x, y, w, h = box
    tpl = frames[0][y:y + h, x:x + w].copy()
    bx, by, prev, motion = x, y, None, []
    for g in frames:
        sx, sy = max(0, bx - 40), max(0, by - 40)
        win = g[sy:by + h + 40, sx:bx + w + 40]
        if win.shape[0] >= h and win.shape[1] >= w:
            _, _, _, (dx, dy) = cv2.minMaxLoc(cv2.matchTemplate(win, tpl, cv2.TM_CCOEFF_NORMED))
            bx, by = sx + dx, sy + dy
            tpl = g[by:by + h, bx:bx + w].copy()
        m = g[by + int(0.68 * h): by + int(0.95 * h), bx + int(0.22 * w): bx + int(0.78 * w)]
        m = cv2.resize(m, (64, 24)).astype(float)
        motion.append(0.0 if prev is None else float(np.abs(m - prev).mean()))
        prev = m
    motion = np.array(motion)
    hop = sr / fps
    env = np.array([np.sqrt((a[int(i * hop):int((i + 1) * hop)] ** 2).mean() + 1e-9) if int(i * hop) < len(a) else 0.0
                    for i in range(len(motion))])
    sm = lambda v: np.convolve(v, np.ones(3) / 3, "same")
    z = lambda v: (v - v.mean()) / (v.std() + 1e-9)
    mz, ez = z(sm(motion)), z(sm(env))
    best = (-2.0, 0)
    for lag in range(-int(0.6 * fps), int(0.6 * fps) + 1):
        if lag >= 0:
            c = np.corrcoef(mz[:len(mz) - lag], ez[lag:])[0, 1]
        else:
            c = np.corrcoef(mz[-lag:], ez[:len(ez) + lag])[0, 1]
        if np.isfinite(c) and c > best[0]:
            best = (float(c), lag)
    return round(best[1] / fps * 1000), round(best[0], 2), fps, None


def sheet(path, out, dur):
    ts = [dur * k / 6 + 0.2 for k in range(6)]
    tiles = []
    for t in ts:
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1",
                        "-vf", "scale=240:-1", out + f".{len(tiles)}.jpg"], check=True)
        tiles.append(cv2.imread(out + f".{len(tiles)}.jpg"))
    cv2.imwrite(out, np.hstack(tiles))
    for i in range(len(tiles)):
        os.remove(out + f".{i}.jpg")


def main():
    path = sys.argv[1]
    sheet_out = sys.argv[sys.argv.index("--sheet") + 1] if "--sheet" in sys.argv else os.path.splitext(path)[0] + "-check.jpg"
    segs, dur = speech_segments(path)
    a, sr = audio(path)
    lag, match, fps, err = lip_sync(path, a, sr)
    hz = pitch(a, sr)
    sheet(path, sheet_out, dur)
    problems = []
    if err:
        problems.append(err)
    if not segs:
        problems.append("no speech found")
    elif segs[0][0] > MAX_SPEECH_START:
        problems.append(f"she starts speaking late, at {segs[0][0]} s")
    if lag is not None and (abs(lag) > MAX_LAG_MS or match < MIN_MATCH):
        problems.append(f"voice and lips do not line up (offset {lag:+} ms, match {match})")
    if hz and not PITCH_RANGE[0] <= hz <= PITCH_RANGE[1]:
        problems.append(f"voice pitch {hz:.0f} Hz is outside her usual range; listen before using")
    result = dict(clip=path, duration=round(dur, 2), speech=segs, lip_sync_ms=lag, lip_match=match,
                  pitch_hz=round(hz), sheet=sheet_out, passed=not problems, problems=problems)
    print(("PASS" if not problems else "FAIL: " + "; ".join(problems)))
    print("Look at the contact sheet too: her face must match grok/refs/anchor.jpg, with no text and no other faces.")
    print(json.dumps(result))
    sys.exit(0 if not problems else 2)


if __name__ == "__main__":
    main()
