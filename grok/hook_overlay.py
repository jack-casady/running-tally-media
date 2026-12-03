#!/usr/bin/env python3
"""Finish a Grok talking clip of Tally as the opening of a Reel.

Usage:
  python3 -I grok/hook_overlay.py --clip news/<date>/grok-hook.mp4 --kit <folder with carousel.py and fonts/> \
      --line "The words she says" --out <hook.mp4> [--then <reel.mp4>] [--check <check.json>]

What it does:
  - trims the silent lead-in and tail (starts 0.3 s before she speaks, ends 0.45 s after)
  - scales to 1080 x 1920, 30 fps, like her Reels
  - burns in her spoken line as captions in her look (DM Sans on a cream box), one sentence at a time,
    timed to her speech, with the first caption on screen from the very first frame
  - adds the "Running Tally · AI character" tag along the bottom
  - nudges the audio by the lip-sync offset that check_clip.py measured, when it is 40 ms or more
  - with --then, puts the finished clip in front of the slides Reel (reel.py render output) as one file
Run check_clip.py first; pass its JSON line saved to a file with --check, or this script measures speech itself.
"""
import argparse
import json
import os
import re
import subprocess
import sys

from PIL import Image, ImageDraw

W, H, FPS = 1080, 1920, 30
L, R, BOT = 96, 984, 1480


def load_kit(kit):
    sys.path.insert(0, os.path.abspath(kit))
    import carousel as C  # noqa: E402  (her slide system: fonts, colors, the gate mark)
    return C


def timings(line, segs, start, end):
    """Caption chunks as (t0, t1, text), relative to the trimmed clip."""
    sents = [s for s in re.split(r"(?<=[.?!])\s+", line.strip()) if s]
    if len(sents) < len(segs):
        parts = [p for s in sents for p in re.split(r"(?<=,)\s+", s)]
        if len(parts) == len(segs):
            sents = parts
    if len(sents) == len(segs):
        starts = [max(0.0, s[0] - start - 0.15) for s in segs]
    else:  # spread the sentences over her speaking time by word count
        words = [len(s.split()) for s in sents]
        total = sum(words)
        voiced = [(a - start, b - start) for a, b in segs]
        span = sum(b - a for a, b in voiced)
        starts, acc = [], 0
        for w in words:
            target = span * acc / total
            for a, b in voiced:
                if target <= b - a:
                    starts.append(max(0.0, a + target - 0.15))
                    break
                target -= b - a
            acc += w
    starts[0] = 0.0  # first caption is on screen from the first frame
    length = end - start
    return [(starts[i], starts[i + 1] if i + 1 < len(sents) else length, s) for i, s in enumerate(sents)]


def caption_layer(C, s):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    f = C.dm(54, 600)
    lines = C.wrap(d, s, f, R - L - 80)
    lh, y0 = 70, 1190 - (len(lines) - 2) * 70 if len(lines) > 2 else 1190
    for i, ln in enumerate(lines):
        tw = d.textlength(ln, font=f)
        x, y = (W - tw) / 2, y0 + i * lh
        d.rounded_rectangle([x - 26, y - 10, x + tw + 26, y + lh - 6], radius=14, fill=C.CREAM + (238,))
        d.text((x, y), ln, font=f, fill=C.INK)
    return im


def tag_layer(C):
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shade = Image.new("L", (1, 380))
    for i in range(380):
        shade.putpixel((0, i), int(150 * (i / 379) ** 1.4))
    band = Image.new("RGBA", (W, 380), (20, 22, 30, 255))
    band.putalpha(shade.resize((W, 380)))
    im.alpha_composite(band, (0, H - 380))
    d = ImageDraw.Draw(im)
    d.line([(L, BOT), (R, BOT)], fill=(250, 247, 238, 140), width=2)
    d.text((L, BOT + 24), "Running Tally · AI character", font=C.dm(26), fill=C.CREAM)
    f = C.fr(30, 600, italic=True)
    tw = d.textlength("Running Tally", font=f)
    d.text((R - tw, BOT + 20), "Running Tally", font=f, fill=C.CREAM)
    C.gate(im, R - tw - 40, BOT + 27, 25, color=C.CREAM)
    return im


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clip", required=True)
    ap.add_argument("--kit", required=True)
    ap.add_argument("--line", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--then")
    ap.add_argument("--check")
    a = ap.parse_args()
    C = load_kit(a.kit)

    if a.check:
        chk = json.loads(open(a.check).read().strip().splitlines()[-1])
        segs, dur, lag = chk["speech"], chk["duration"], chk.get("lip_sync_ms") or 0
    else:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import check_clip
        segs, dur = check_clip.speech_segments(a.clip)
        lag = 0
    if not segs:
        sys.exit("no speech found in the clip")
    start = max(0.0, segs[0][0] - 0.3)
    end = min(dur, segs[-1][1] + 0.45, start + 9.0)
    length = end - start
    caps = [(t0, t1, caption_layer(C, s)) for t0, t1, s in timings(a.line, segs, start, end)]
    tag = tag_layer(C)
    shift = lag / 1000 if abs(lag) >= 40 else 0.0   # voice after the mouth: start the audio a little later in the source

    hook = a.out if not a.then else os.path.splitext(a.out)[0] + "-hook.mp4"
    dec = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-ss", f"{start:.3f}", "-i", a.clip, "-t", f"{length:.3f}",
                            "-vf", f"scale={W}:{H}:flags=lanczos,fps={FPS}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           stdout=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-ss", f"{start + shift:.3f}", "-i", a.clip, "-map", "0:v", "-map", "1:a",
                            "-af", f"atrim=0:{length:.3f},afade=t=out:st={max(0, length - 0.3):.3f}:d=0.3,aresample=44100",
                            "-c:v", "libx264", "-crf", "18", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                            "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-shortest", hook], stdin=subprocess.PIPE)
    n, size = 0, W * H * 3
    while True:
        buf = dec.stdout.read(size)
        if len(buf) < size:
            break
        t = n / FPS
        im = Image.frombytes("RGB", (W, H), buf).convert("RGBA")
        im.alpha_composite(tag)
        for t0, t1, layer in caps:
            if t0 <= t < t1:
                im.alpha_composite(layer)
        enc.stdin.write(im.convert("RGB").tobytes())
        n += 1
    enc.stdin.close()
    assert enc.wait() == 0 and dec.wait() == 0, "rendering the clip failed"

    if a.then:
        d = os.path.dirname(os.path.abspath(a.out))
        lst = os.path.join(d, "_hook_list.txt")
        # re-encode the slides' audio to match the clip so the two join cleanly
        slides = os.path.join(d, "_slides_aac.mp4")
        subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-i", a.then, "-c:v", "copy", "-c:a", "aac",
                               "-b:a", "128k", "-ar", "44100", "-ac", "2", slides])
        open(lst, "w").write(f"file '{os.path.abspath(hook)}'\nfile '{slides}'\n")
        subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst,
                               "-c", "copy", "-movflags", "+faststart", a.out])
        os.remove(lst)
        os.remove(slides)
    print(f"done {a.out}: clip {start:.2f} to {end:.2f} s of the original, audio nudged {shift * 1000:+.0f} ms, "
          f"{len(caps)} captions")


if __name__ == "__main__":
    main()
