# Tally's reference photos

## Her five settings (use these first for clip Reels)

Made December 3, 2026 from her character bible: her three looks (work: coral blazer over a plain tee; weekend: crewneck sweatshirt and canvas tote; out with friends: black top and hoops) in her own places. Each is already 9:16 and was checked against `anchor.jpg`.

| File | Where and when | Look | Fits stories about |
| --- | --- | --- | --- |
| `sets/kitchen-radiator.jpg` | Her kitchen table by the radiator, evening | Grey crewneck, hoops, notebook and speckled mug | Budgeting, bills, the credit card, saving, the oh-no fund |
| `sets/n-platform.jpg` | The elevated N platform, grey morning | Coral blazer, white tee, cream scarf, tote, notebook | Paychecks, the 401(k), the commute, the market at the open |
| `sets/agency-desk.jpg` | Her desk at the Flatiron agency, after hours | Coral blazer over grey tee, laptop, notebook | Benefits, raises, work money, the market during the day |
| `sets/bodega.jpg` | Sal's bodega counter, Lotto asleep on the newspapers | Cream crewneck, camel coat, tote, iced coffee | Prices, inflation, small purchases, holiday spending |
| `sets/ditmars-happy-hour.jpg` | The Ditmars bar with the $6 happy hour, Friday night | Black top, hoops, a beer | The week's recap, spending with friends, splitting the bill |

**Rotation:** pick the setting that fits the story, never the same one as the previous clip Reel (check the `start_image` in the newest `*-hook*.json` under `grok/done/`), and use all five at least once across the eight clip dates. Every setting needs `"start_crop": "9:16"` only if you use a photo from `bank/`; these are already 9:16. Small things to watch: the agency notebook has a little label, and the bar has blurred people behind her; the clip check's contact sheet should show no readable text and no faces but hers.

The other candidates are in `grok/sets/candidates/`.

## Her original photos

Sent by Jack on December 3, 2026. Use these, never an earlier Grok output, as the starting point for anything with her face.

**References (send with every portrait job):**

| File | Original | What it is |
| --- | --- | --- |
| `anchor.jpg` | IMG_6620 | Head-on, elevated platform, overcast, coral blazer, tote. Her main reference. |
| `three-quarter.jpg` | IMG_6632 | Platform, looking left, iced coffee and notebook |
| `profile.jpg` | IMG_6622 | Sidewalk profile with phone; cropped to remove the garbled awning lettering |

**Start frames for talking clips** (`bank/`): `couch-notebook-1.jpg` (IMG_7241), `couch-notebook-2.jpg` (IMG_7240), `cafe-grey-sweatshirt.jpg` (IMG_6636), `stoop-coral-selfie.jpg` (IMG_6627), `stoop-cream-sweater.jpg` (IMG_6630), `cafe-table-coral.jpg` (IMG_6628), `sidewalk-leather-phone.jpg` (IMG_6631). Point-of-view shots with no face: `pov-rain-window.jpg` (IMG_6638), `pov-iced-coffee-notebook.jpg` (IMG_6623).

Most are 2:3, so set `"start_crop": "9:16"` on video jobs for Reels. The stoop shots read as Brooklyn brownstones, not Astoria; prefer the couch, café and platform frames.

Left out on purpose: the 21-shot contact sheet, the notebook with fake handwriting, the rooftop shots with the Manhattan skyline, the group shot with friends' faces, and the street shot with a printed T-shirt.
