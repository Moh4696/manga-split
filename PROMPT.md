# How this was built

- **Built with:** Claude Opus 5.6 in Claude Code, by exploraX, 2026-12-24.
- **Inputs:** the idea of a split-screen film with a clip on one side and its manga page on the other, and footage from the author's own game, Halftone Rally, for testing and the demo. The code, prompts and text were all written for this repo.
- **Tested:** `tests/test_msplit.py` builds films from generated clips with known cuts (hard cuts, a flash, a dissolve, a fade, a fast pan, black bars, vertical, square, rotated, 24 and 60 fps) and checks the frames, colours and sizes. The image-model route was tested with stand-in images, not with a particular model.

## Prompt to recreate this repo

> Build an open-source agent skill, `manga-split`, that turns any video into a split-screen film: the clip on one side, and the manga page it could have come from on the other, with a new page on every cut. Python standard library and ffmpeg only. Ship it as a standalone repo, installable with `npx skills add`, plus Claude Code, Codex, Cursor and Gemini manifests and a no-Node shell installer.
>
> **Plan.** Read the clip at one constant frame rate everywhere, and use frame numbers as the only clock. Find cuts by comparing small frames: a hard cut stands above its own neighbourhood, a flash does not count because the old picture returns, a dissolve is a large slow change whose middle looks like both pictures, and a fade is one whose middle looks like neither. Group shots into pages of 1.6 to 5 seconds. For each panel let five frames compete and keep the crispest. Crop towards the most detailed part. If every panel comes from one shot, move in closer on the smallest. Trim baked-in black bars.
>
> **Page.** Slice a rectangle into rows and rows into panels with slanted lines and gutters, so every panel is a convex polygon. Vary sizes and lean by page number, repeatably. Fit the page into whatever the clip leaves free on the canvas, below a landscape clip or beside a vertical one. Never crop the clip.
>
> **Ink engine.** Three styles as ffmpeg filter graphs, drawn at twice the size and reduced: `manga` (difference-of-blurs outlines, two sheets of dot tone, white lines inside blacks, focus lines on the fastest panel), `storyboard` (pencil and hatching on warm paper), `comic` (heavy blacks, line hatching, one spot colour on cream).
>
> **Image models.** Do not ask a model for a layout. Export the page with the film frames already in their panels, padded to a common shape, with a prompt that asks only for a redraw. Bring the result back, remove the padding and cut the panels again along the same gutters.
>
> **Film.** Hard page changes on the exact frame, optional one-at-a-time panels, optional user logo, original sound. Read the finished film back and fail if any page changes on the wrong frame.
>
> **Checks.** CI builds films from generated clips with known cuts on two Python versions, tests the installer, and validates the skill and manifests. No em dashes anywhere.
