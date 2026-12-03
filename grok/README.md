# Grok media for Tally

This folder makes Tally's images and talking clips with xAI's Grok Imagine API, so a Reel can open on her face without anyone opening the Grok app.

## How it works

1. Save a job file in `grok/jobs/` and push it to `main`.
2. The **Grok media** GitHub Action runs `grok/generate.py`, which sends the job to xAI.
3. The result is saved where the job's `out` says, the job moves to `grok/done/` (with its cost) or `grok/failed/` (with the reason), and the Action pushes it all back to `main`. A run takes about 1 to 5 minutes; pull `main` to get the files.

Jobs run in file-name order, so start names with the date and a number: `2026-12-09-01-still.json`, `2026-12-09-02-hook.json`.

## Setup (once)

- An xAI developer account at console.x.ai with **prepaid credits** ($40 for the December–January test). Monthly invoicing stays off, so the account stops when the credit runs out.
- An API key from the console, saved in this repository under **Settings → Secrets and variables → Actions → New repository secret**, named `XAI_API_KEY`.
- Tally's reference photos in `grok/refs/`: `anchor.jpg` (the head-on platform portrait), `three-quarter.jpg`, `profile.jpg`.

## Spending

Every request is logged in `grok/spend.csv`. The script refuses a job once the log plus that job's estimate would pass $40 (`GROK_BUDGET_USD` in the workflow). Prices used for the estimate, from xAI's pricing page as of December 2026:

| What | Default model | Price |
| --- | --- | --- |
| Video, 720p | grok-imagine-video-1.5 | $0.14 a second (8 s ≈ $1.12) |
| Still, 2K low | grok-imagine-image-2.0 | $0.06 an image |
| Each photo sent in | either | $0.01 |

## The two kinds of job

**A still of Tally in a new scene** (pick the best candidate before animating it):

```json
{
  "kind": "image",
  "prompt": "Use the woman in the reference images. Keep her face exactly the same: eye shape, eyebrows, freckles, nose, lips, hairline, and messy dark-brown updo. She looks 23. Do not change her features, age, or build. [SCENE, with her kit items]. Realistic phone-camera photo, natural light, slight grain. No readable text, no logos, no brand names, no other people's faces. Vertical, 9:16.",
  "refs": ["grok/refs/anchor.jpg", "grok/refs/three-quarter.jpg", "grok/refs/profile.jpg"],
  "n": 3,
  "aspect_ratio": "9:16",
  "out": "news/2026-12-09/grok/still.jpg"
}
```

Saves `still-1.jpg`, `still-2.jpg`, `still-3.jpg`. Keep one only if her eyes, brows, freckles, hairline and age match the anchor.

**A talking clip** from a still or any photo of her:

```json
{
  "kind": "video",
  "prompt": "Animate this photo. Keep her face, hair, outfit, and the setting exactly as they are. [ACTION]. She says, in the voice <AUDIO_0>, warm, dry and unhurried: \"[LINE]\" Natural handheld phone-camera feel with a very slow push in. Quiet room tone only. No music. No on-screen text, captions, subtitles, or logos.",
  "start_image": "news/2026-12-09/grok/still-2.jpg",
  "duration": 8,
  "resolution": "720p",
  "out": "news/2026-12-09/grok/hook.mp4"
}
```

A clip with a `start_image` takes that photo's shape. Her photos are 2:3, so add `"start_crop": "9:16"` (and `"focus_x"` to slide the crop) for Reels. Every clip with audio uses her voice, the xAI preset **Ara** (Jack picked it on December 3, 2026), so she sounds the same every time. Say `<AUDIO_0>` in the prompt where she speaks; the script adds it if missing. Her voice caps clips at 720p. Set `"voice": "none"` only for a clip with no speech. Other fields: `refs`, `audio` (false for silent), `model`, `quality`; see the top of `generate.py`. Her photos and start frames are in `grok/refs/`.

## Rules for every job

- Never change her voice. It is Ara, set once in the workflow (`GROK_VOICE`); don't describe a different voice in a prompt.
- Spell numbers out in the spoken line ("nine hundred thirty dollars"); AI voices stumble on digits.
- No readable text, no other people's faces, no bank screens, statements or receipts. Numbers go on the math slides afterward.
- Clip Reels carry the Lore & Ledger AI tag on every frame and Instagram's AI label when posted.
- Reject any clip where her face drifts; re-run from the anchor, never from an earlier output.

## Making a Reel that opens on Tally (the December 2026 to January 2027 test)

1. **Job.** Save `grok/jobs/<date>-01-hook.json` (a talking clip, above) with `"out": "news/<date>/grok-hook.mp4"`, a start frame from her five settings in `grok/refs/sets/` (see the rotation in `grok/refs/README.md`; never the same setting twice in a row), `"start_crop": "9:16"`, `"duration": 7`, `"resolution": "720p"`. Push to `main` and wait for `grok/done/` or `grok/failed/` to get the job's record.
2. **Check.** `pip install opencv-python-headless numpy`, then `python3 -I grok/check_clip.py news/<date>/grok-hook.mp4 > check.txt`. It fails a clip whose voice and lips don't line up, whose voice starts late or sounds off, and makes a contact sheet. Look at the sheet: her face must match `grok/refs/anchor.jpg`, with no text and no other faces. One retry is allowed (`<date>-02-hook-retry.json`).
3. **Finish.** With her Reel kit (carousel.py, reel.py and fonts/ in one folder) and the slides Reel rendered: `python3 -I grok/hook_overlay.py --clip news/<date>/grok-hook.mp4 --kit <kit folder> --line "<what she says>" --check check.txt --then <slides reel.mp4> --out news/<date>/reel.mp4`. It trims the silent start, adds her captions with the word she is saying highlighted in her rose pink (no tag on the clip; the slides, end card and Instagram's AI label carry the disclosure), and puts the clip in front of the slides.
4. **Look** at the first frame and two later frames of the finished file before scheduling it.

`haarcascade_frontalface_default.xml` is OpenCV's standard face detector (Intel License Agreement, kept as distributed); `check_clip.py` uses it to find her face.
