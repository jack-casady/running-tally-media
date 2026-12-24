#!/usr/bin/env python3
"""Make Tally's images and video clips with xAI's Grok Imagine API.

Each JSON file in grok/jobs/ is one request. Jobs run in file-name order, so a
still made by one job can be the starting frame of the next. Finished jobs move
to grok/done/ with what they cost; failed jobs move to grok/failed/ with the
reason. Every request is logged in grok/spend.csv, and no job starts once that
log plus the job's estimated cost would pass GROK_BUDGET_USD.

Job fields (see grok/README.md for examples):
  kind          "image", "video" or "speech" (speech: prompt is the script to read, voice is
                required, out ends in .mp3; word timings are saved beside it as .json)
  prompt        what to make
  out           where to save it in this repository (.jpg for images, .mp4 for video)
  start_image   video only: repository path of the photo to use as the first frame
  refs          repository paths of reference photos (images: up to 5; video: optional)
  n             images only: how many candidates, saved as name-1.jpg, name-2.jpg, ...
  duration      video only: seconds, 1 to 15 (default 8)
  aspect_ratio  default "9:16"; a video with a start_image takes that image's shape
  resolution    video: "480p", "720p" (default) or "1080p"; images: "1k" or "2k" (default)
  quality       images only: "low" (default) or "medium"
  audio         video only: true (default) for her voice and room sound, false for silent
  voice         video only: her xAI preset voice. Defaults to Ara (GROK_VOICE) on every clip
                with audio, so she always sounds the same; "none" turns it off. Refer to it in
                the prompt as <AUDIO_0> (added if missing). 720p at most.
  start_crop    video only: crop the start_image to this shape first, e.g. "9:16"
  focus_x       where to centre that crop across the photo, 0 to 1 (default 0.5)
  model         optional override of the default model
"""

import base64
import csv
import datetime as dt
import io
import json
import os
import pathlib
import sys
import traceback

import requests
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parent.parent
GROK = ROOT / "grok"
JOBS = GROK / "jobs"
DONE = GROK / "done"
FAILED = GROK / "failed"
SPEND_LOG = GROK / "spend.csv"
BUDGET_USD = float(os.environ.get("GROK_BUDGET_USD", "80"))
TALLY_VOICE = os.environ.get("GROK_VOICE", "ara")  # Jack picked Ara on Dec 3, 2026

DEFAULT_MODEL = {"image": "grok-imagine-image-2.0", "video": "grok-imagine-video-1.5"}

# Published prices, used to estimate a job before it runs. The cost xAI reports
# back is what gets logged when it is available.
VIDEO_PER_SECOND = {
    "grok-imagine-video-1.5": {"480p": 0.08, "720p": 0.14, "1080p": 0.25},
    "grok-imagine-video-1.5-lite": {"480p": 0.02, "720p": 0.03, "1080p": 0.14},
    "grok-imagine-video": {"480p": 0.05, "720p": 0.07},
}
IMAGE_EACH = {
    "grok-imagine-image-2.0": {("1k", "low"): 0.04, ("2k", "low"): 0.06,
                               ("1k", "medium"): 0.06, ("2k", "medium"): 0.08},
    "grok-imagine-image": {("1k", "low"): 0.02, ("2k", "low"): 0.02},
    "grok-imagine-image-quality": {("1k", "low"): 0.05, ("2k", "low"): 0.07},
}
INPUT_IMAGE_EACH = 0.01

SPEECH_PER_CHAR = 15 / 1_000_000  # xAI text to speech, $15 per million characters

SPEND_FIELDS = ["finished_at", "job", "kind", "model", "outputs", "cost_usd", "cost_source"]


class JobError(Exception):
    pass


def repo_path(value, *, must_exist):
    """Resolve a path given in a job, refusing anything outside the repository."""
    if not isinstance(value, str) or not value or value.startswith("/"):
        raise JobError(f"path must be a relative path in the repository: {value!r}")
    path = (ROOT / value).resolve()
    if ROOT not in path.parents:
        raise JobError(f"path leaves the repository: {value!r}")
    first = path.relative_to(ROOT).parts[0]
    if first in (".git", ".github") or path.is_relative_to(GROK / "jobs"):
        raise JobError(f"path is not allowed: {value!r}")
    if must_exist and not path.is_file():
        raise JobError(f"file not found in the repository: {value!r}")
    return path


def crop_to(img, shape, focus_x=0.5, focus_y=0.5):
    """Crop an image to an aspect ratio such as "9:16", keeping the focus point in frame."""
    try:
        a, b = (float(x) for x in shape.split(":"))
    except ValueError:
        raise JobError(f"start_crop must look like 9:16, not {shape!r}")
    w, h = img.size
    if w / h > a / b:
        new_w = round(h * a / b)
        x0 = min(max(round(focus_x * w - new_w / 2), 0), w - new_w)
        return img.crop((x0, 0, x0 + new_w, h))
    new_h = round(w * b / a)
    y0 = min(max(round(focus_y * h - new_h / 2), 0), h - new_h)
    return img.crop((0, y0, w, y0 + new_h))


def data_uri(path, max_side=2048, crop=None, focus_x=0.5):
    """Send a photo inline as a JPEG data URI, cropped if asked and scaled down if very large."""
    with Image.open(path) as img:
        img = img.convert("RGB")
        if crop:
            img = crop_to(img, crop, focus_x=float(focus_x))
        img.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def spent_so_far():
    if not SPEND_LOG.exists():
        return 0.0
    with SPEND_LOG.open(newline="") as f:
        return sum(float(row["cost_usd"] or 0) for row in csv.DictReader(f))


def log_spend(row):
    new = not SPEND_LOG.exists()
    with SPEND_LOG.open("a", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=SPEND_FIELDS)
        if new:
            writer.writeheader()
        writer.writerow(row)


def settings(job):
    kind = job.get("kind")
    if kind not in ("image", "video", "speech"):
        raise JobError('kind must be "image", "video" or "speech"')
    if not str(job.get("prompt", "")).strip():
        raise JobError("prompt is empty")
    if kind == "speech":
        if not job.get("voice"):
            raise JobError('a speech job must name its "voice" (Tally is ara, Richard is altair)')
        return dict(kind=kind, model="grok-tts", voice=str(job["voice"]),
                    estimate=len(job["prompt"]) * SPEECH_PER_CHAR)
    model = job.get("model") or DEFAULT_MODEL[kind]
    refs = job.get("refs") or []
    if not isinstance(refs, list):
        raise JobError("refs must be a list of paths")
    if kind == "image":
        resolution = job.get("resolution", "2k")
        quality = job.get("quality", "low")
        n = int(job.get("n", 1))
        if not 1 <= n <= 4:
            raise JobError("n must be 1 to 4")
        if len(refs) > 5:
            raise JobError("images take at most 5 reference photos")
        price = IMAGE_EACH.get(model, {}).get((resolution, quality))
        if price is None:
            raise JobError(f"no price on file for {model} at {resolution}/{quality}")
        estimate = n * (price + INPUT_IMAGE_EACH * len(refs))
        return dict(kind=kind, model=model, refs=refs, resolution=resolution,
                    quality=quality, n=n, estimate=estimate)
    duration = int(job.get("duration", 8))
    if not 1 <= duration <= 15:
        raise JobError("duration must be 1 to 15 seconds")
    resolution = job.get("resolution", "720p")
    # Her voice: every talking clip uses the same preset unless the job says "voice": "none".
    voice = job.get("voice", TALLY_VOICE if job.get("audio", True) else None)
    if not voice or str(voice).lower() == "none":
        voice = None
    if voice:
        if model != "grok-imagine-video-1.5":
            raise JobError(f"her voice ({voice}) needs grok-imagine-video-1.5; "
                           'use that model or set "voice": "none" for a silent or voiceless clip')
        if resolution == "1080p":
            raise JobError(f"her voice ({voice}) works up to 720p; use 720p")
    price = VIDEO_PER_SECOND.get(model, {}).get(resolution)
    if price is None:
        raise JobError(f"no price on file for {model} at {resolution}")
    inputs = len(refs) + (1 if job.get("start_image") else 0)
    estimate = duration * price + INPUT_IMAGE_EACH * inputs
    return dict(kind=kind, model=model, refs=refs, resolution=resolution,
                duration=duration, estimate=estimate, voice=voice)


def make_image(client, job, s, out):
    if out.suffix.lower() not in (".jpg", ".jpeg"):
        raise JobError("an image job's out must end in .jpg")
    refs = [data_uri(repo_path(p, must_exist=True)) for p in s["refs"]]
    # Ask for links, not inline images: three 2K images inline pass the SDK's 20 MB reply limit
    # (December 3, 2026: RESOURCE_EXHAUSTED, 28 MB).
    common = dict(prompt=job["prompt"], model=s["model"], image_format="url",
                  aspect_ratio=job.get("aspect_ratio", "9:16"),
                  resolution=s["resolution"], quality=s["quality"])
    if len(refs) == 1:
        common["image_url"] = refs[0]
    elif refs:
        common["image_urls"] = refs
    if s["n"] == 1:
        results = [client.image.sample(**common)]
        paths = [out]
    else:
        results = client.image.sample_batch(n=s["n"], **common)
        paths = [out.with_name(f"{out.stem}-{i}{out.suffix}") for i in range(1, len(results) + 1)]
    cost, written = 0.0, []
    for result, path in zip(results, paths):
        if not result.respect_moderation:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            link = result.url
        except ValueError:
            link = None
        if link:
            response = requests.get(link, timeout=180)
            response.raise_for_status()
            path.write_bytes(response.content)
        else:
            path.write_bytes(result.image)
        written.append(path)
        cost += result.cost_usd or 0.0
    reported = all(r.cost_usd is not None for r in results)
    if not written:
        raise JobError("xAI's moderation held back every image in this job")
    return written, (cost if reported else None)


def make_video(client, job, s, out):
    if out.suffix.lower() != ".mp4":
        raise JobError("a video job's out must end in .mp4")
    args = dict(prompt=job["prompt"], model=s["model"], duration=s["duration"],
                resolution=s["resolution"], generate_audio=bool(job.get("audio", True)),
                timeout=dt.timedelta(minutes=20))
    if job.get("start_image"):
        args["image_url"] = data_uri(repo_path(job["start_image"], must_exist=True),
                                     crop=job.get("start_crop"), focus_x=job.get("focus_x", 0.5))
    else:
        args["aspect_ratio"] = job.get("aspect_ratio", "9:16")
    if s["refs"]:
        args["reference_image_urls"] = [data_uri(repo_path(p, must_exist=True)) for p in s["refs"]]
    if s["voice"]:
        args["reference_audios"] = [{"voice_id": str(s["voice"])}]
        if "<AUDIO_0>" not in args["prompt"]:
            args["prompt"] += " She speaks in the voice <AUDIO_0>."
    result = client.video.generate(**args)
    if not result.respect_moderation:
        raise JobError("xAI's moderation held back this video")
    response = requests.get(result.url, timeout=300)
    response.raise_for_status()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(response.content)
    return [out], result.cost_usd


def make_speech(client, job, s, out):
    if out.suffix.lower() != ".mp3":
        raise JobError("a speech job's out must end in .mp3")
    response = requests.post(
        "https://api.x.ai/v1/tts", timeout=180,
        headers={"Authorization": f"Bearer {os.environ['XAI_API_KEY']}"},
        json={"text": job["prompt"], "voice_id": s["voice"], "language": "en",
              "speed": float(job.get("speed", 1.0)), "with_timestamps": True,
              "output_format": {"codec": "mp3", "sample_rate": 44100, "bit_rate": 192000}})
    if response.status_code != 200:
        raise JobError(f"text to speech said {response.status_code}: {response.text[:300]}")
    data = response.json()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(base64.b64decode(data["audio"]))
    timings = out.with_suffix(".json")
    timings.write_text(json.dumps({"duration": data.get("duration"), **data.get("audio_timestamps", {})}))
    return [out, timings], None


def write_record(folder, job_file, job, **extra):
    folder.mkdir(parents=True, exist_ok=True)
    record = dict(job, **extra)
    (folder / job_file.name).write_text(json.dumps(record, indent=2) + "\n")
    job_file.unlink()


def main():
    job_files = sorted(JOBS.glob("*.json"))
    if not job_files:
        print("No jobs waiting.")
        return 0
    if not os.environ.get("XAI_API_KEY"):
        print("XAI_API_KEY is not set: add it under Settings > Secrets and variables > Actions. "
              "The jobs stay in grok/jobs/ and will run once it is there.")
        return 1

    import xai_sdk  # imported late so a missing key fails with the message above
    client = xai_sdk.Client(api_key=os.environ["XAI_API_KEY"])
    failures = 0
    for job_file in job_files:
        now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        try:
            job = json.loads(job_file.read_text())
        except json.JSONDecodeError as e:
            write_record(FAILED, job_file, {"raw": job_file.read_text()},
                         error=f"not valid JSON: {e}", failed_at=now)
            failures += 1
            continue
        try:
            s = settings(job)
            out = repo_path(job.get("out"), must_exist=False)
            spent = spent_so_far()
            if spent + s["estimate"] > BUDGET_USD:
                raise JobError(f"budget: ${spent:.2f} spent, this job is about ${s['estimate']:.2f}, "
                               f"the cap is ${BUDGET_USD:.2f}")
            print(f"{job_file.name}: {s['kind']} with {s['model']}, about ${s['estimate']:.2f}")
            maker = {"image": make_image, "video": make_video, "speech": make_speech}[s["kind"]]
            written, reported = maker(client, job, s, out)
            cost = reported if reported is not None else s["estimate"]
            outputs = [str(p.relative_to(ROOT)) for p in written]
            log_spend(dict(finished_at=now, job=job_file.stem, kind=s["kind"], model=s["model"],
                           outputs=" ".join(outputs), cost_usd=f"{cost:.4f}",
                           cost_source="xai" if reported is not None else "estimate"))
            write_record(DONE, job_file, job, outputs=outputs, cost_usd=round(cost, 4),
                         model=s["model"], finished_at=now)
            print(f"  saved {', '.join(outputs)} for ${cost:.2f}")
        except Exception as e:  # record the reason and move on to the next job
            failures += 1
            reason = str(e) if isinstance(e, JobError) else f"{type(e).__name__}: {e}"
            print(f"{job_file.name} failed: {reason}")
            if not isinstance(e, JobError):
                traceback.print_exc()
            write_record(FAILED, job_file, job, error=reason, failed_at=now)
    print(f"Spent so far: ${spent_so_far():.2f} of ${BUDGET_USD:.2f}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
