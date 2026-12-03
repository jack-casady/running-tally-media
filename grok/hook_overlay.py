#!/usr/bin/env python3
"""Finish a Grok talking clip of Tally as the opening of a Reel.

Usage:
  python3 -I grok/hook_overlay.py --clip news/<date>/grok-hook.mp4 --kit <folder with carousel.py and fonts/> \
      --line "The words she says" --out <hook.mp4> [--then <reel.mp4>] [--check <check.json>]

What it does:
  - trims the silent lead-in and tail (starts 0.3 s before she speaks, ends 0.45 s after)
  - scales to 1080 x 1920, 30 fps, like her Reels
  - burns in her spoken line as captions in her look (DM Sans on a cream box), one sentence at a time,
    timed to her speech, with the first caption on screen from the very first frame; the word she is
    saying is highlighted in her rose pink (Jack's call, December 3, 2026: captions only, no tag on the clip)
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
L, R = 96, 984


def load_kit(kit):
    sys.path.insert(0, os.path.abspath(kit))
    import carousel as C  # noqa: E402  (her slide system: fonts, colors, the gate mark)
    return C


def timings(line, segs, start, end):
    """Caption chunks as dicts: t0..t1 on screen, s0..s1 when she says it, relative to the trimmed clip."""
    sents = [x for x in re.split(r"(?<=[.?!])\s+", line.strip()) if x]
    if len(sents) < len(segs):
        parts = [p for x in sents for p in re.split(r"(?<=,)\s+", x)]
        if len(parts) == len(segs):
            sents = parts
    length = end - start
    voiced = [(max(0.0, a - start), min(length, b - start)) for a, b in segs]
    if len(sents) == len(segs):
        spoken = voiced
    elif len(sents) > len(segs):
        # more sentences than pauses: keep sentences together inside her pauses, choosing the grouping whose
        # word counts best match how long each stretch of speech lasts, then spread within each stretch
        from itertools import combinations
        words = [len(x.split()) for x in sents]
        total, span = sum(words), sum(b - a for a, b in voiced)
        best = None
        for cuts in combinations(range(1, len(sents)), len(segs) - 1):
            bounds = (0,) + cuts + (len(sents),)
            err = sum(abs(sum(words[bounds[g]:bounds[g + 1]]) / total - (voiced[g][1] - voiced[g][0]) / span)
                      for g in range(len(segs)))
            if best is None or err < best[0]:
                best = (err, bounds)
        bounds = best[1]
        spoken = []
        for g, (a, b) in enumerate(voiced):
            grp = words[bounds[g]:bounds[g + 1]]
            acc = 0
            for w in grp:
                spoken.append((a + (b - a) * acc / sum(grp), a + (b - a) * (acc + w) / sum(grp)))
                acc += w
    else:  # spread the sentences over her speaking time by word count
        words = [len(x.split()) for x in sents]
        total = sum(words)
        span = sum(b - a for a, b in voiced)
        marks, acc = [], 0
        for w in words + [0]:
            target = span * acc / total
            for a, b in voiced:
                if target <= b - a + 1e-6:
                    marks.append(a + target)
                    break
                target -= b - a
            acc += w
        spoken = [(marks[i], marks[i + 1]) for i in range(len(sents))]
    out = []
    for i, x in enumerate(sents):
        t0 = 0.0 if i == 0 else max(0.0, spoken[i][0] - 0.15)  # first caption is on screen from the first frame
        t1 = max(0.0, spoken[i + 1][0] - 0.15) if i + 1 < len(sents) else length
        out.append(dict(t0=t0, t1=t1, text=x, s0=spoken[i][0], s1=spoken[i][1]))
    return out


def word_times(words, s0, s1):
    """When each word starts, spread over the time she says the sentence, weighted by word length."""
    weights = [len(re.sub(r"[^\w]", "", w)) + 2 for w in words]
    total = sum(weights)
    times, acc = [], 0
    for wt in weights:
        times.append(s0 + (s1 - s0) * acc / total)
        acc += wt
    return times


def caption(C, chunk):
    """A cream caption box plus one highlight layer per word (her rose pink behind the word being said)."""
    f = C.dm(54, 600)
    base = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(base)
    lines = C.wrap(d, chunk["text"], f, R - L - 80)
    if len(lines) >= 2 and len(lines[-1].split()) == 1 and len(lines[-2].split()) >= 3:
        # no single word left alone on the last line: move one word down
        prev, last = lines[-2].rsplit(" ", 1)
        lines[-2:] = [prev, last + " " + lines[-1]]
    lh = 72
    y0 = 1190 - max(0, len(lines) - 2) * lh
    words, highlights = [], []
    space = d.textlength(" ", font=f)
    for i, ln in enumerate(lines):
        tw = d.textlength(ln, font=f)
        x, y = (W - tw) / 2, y0 + i * lh
        d.rounded_rectangle([x - 26, y - 10, x + tw + 26, y + lh - 8], radius=14, fill=C.CREAM + (240,))
        d.text((x, y), ln, font=f, fill=C.INK)
        for w in ln.split(" "):
            ww = d.textlength(w, font=f)
            hl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            hd = ImageDraw.Draw(hl)
            hd.rounded_rectangle([x - 8, y - 4, x + ww + 8, y + lh - 14], radius=10, fill=C.ROSE + (255,))
            hd.text((x, y), w, font=f, fill=C.CREAM)
            words.append(w)
            highlights.append(hl)
            x += ww + space
    times = word_times(words, chunk["s0"], chunk["s1"])
    spans = [(times[k], times[k + 1] if k + 1 < len(times) else chunk["s1"], highlights[k]) for k in range(len(words))]
    return base, spans


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clip", required=True)
    ap.add_argument("--kit", required=True)
    ap.add_argument("--line", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--then")
    ap.add_argument("--check")
    ap.add_argument("--max", type=float, default=9.0, help="longest the clip may run, in seconds (default 9)")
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
    end = min(dur, segs[-1][1] + 0.45, start + a.max)
    length = end - start
    caps = []
    for chunk in timings(a.line, segs, start, end):
        base, spans = caption(C, chunk)
        caps.append((chunk["t0"], chunk["t1"], base, spans))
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
        for t0, t1, base, spans in caps:
            if t0 <= t < t1:
                im.alpha_composite(base)
                for w0, w1, hl in spans:
                    if w0 <= t < w1:
                        im.alpha_composite(hl)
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
