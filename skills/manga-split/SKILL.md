---
name: manga-split
description: Turns a video into a split-screen film with the clip on one side and, beside or below it, the manga page it could have come from, with a new page on every cut. Finds the cuts, picks the sharpest frame for each panel, lays out slanted panels and draws them for free with a built-in ink engine in manga, pencil storyboard or spot-colour comic style, or writes a layout and prompt per page for any image model that can redraw a picture. Works with landscape, square and vertical clips, keeps the sound, can add the user's own logo and can bring panels in one at a time. Use when someone wants "manga panels under my video", "manga to anime", "anime with its manga page", "storyboard next to the shot", "comic version of this clip", "split screen with the panels", or sends a clip and asks for a page-to-screen comparison. It needs a finished clip to work from, and it does not copy pages of published manga.
---

# manga-split

A film that plays the clip and shows the page it could have been adapted from. It works when the page and the clip clearly tell the same moment, so most of your attention goes into which frames sit in the panels.

Everything runs through `scripts/msplit.py` (Python 3.9+ and ffmpeg 6+, no packages). Paths below are relative to this skill's folder.

## Before you start

- The clip should be the user's own, or one they have the right to use. If it plainly is not (a scene from a released anime or film, another creator's post), say so and ask before going on.
- The pages are drawn from the clip. Never paste in or imitate pages of a published manga.
- Do not ask about styles, panel counts or formats unless the user cares. Pick, say what you picked, and offer to change it.

## The quick way

```bash
python3 scripts/msplit.py auto clip.mp4 --reveal
```

This plans, draws and builds `clip-manga.mp4`, and keeps the project in `clip-manga/`. It costs nothing. Always do this first, even when the user wants pages from an image model: it proves the cuts and frames before anything is spent.

Then look at two pictures before you show the film to anyone:

1. `clip-manga/overview.jpg`: one row per page, panels left to right. Each row should tell its stretch of the clip. Fix what does not (next section).
2. `clip-manga/pages.jpg`: the drawn pages.

`build` reads the finished film back and fails if any page changes on the wrong frame, so you do not have to check the timing by eye.

## Step by step, when something needs fixing

```bash
python3 scripts/msplit.py new clip.mp4            # plan: prints each page, its times, and why it starts there
python3 scripts/msplit.py frame clip-manga --page 2 --panel 1 --at 3.4 --focus 0.3,0.5 --zoom 1.4
python3 scripts/msplit.py draw clip-manga --style comic --tint 3aa0d8
python3 scripts/msplit.py build clip-manga --reveal --logo mine.png
```

| What you see | What to do |
| --- | --- |
| A cut was missed, or two shots share a row | `new --force --sensitivity 1.5`, or give the times yourself: `--cuts 2.4,5.1` |
| Pages change where nothing is cut | `--sensitivity 0.6` |
| A page is marked "dissolve, check it" | Look at the clip there. The page changes at the middle of the dissolve; move it with `--cuts` if it feels early or late |
| Pages rush past | `--shortest 2.5` |
| One long shot gets several pages and should not | `--longest 12` |
| A panel shows a blink, a blur or the wrong moment | `frame --at` with a better time |
| The subject is cut off by the panel | `frame --focus across,down`, from 0 to 1. The middle is `0.5,0.5` |
| Focus lines get in the way, or are missing | `frame --lines off` or `on` |
| The clip has game HUD, subtitles or a watermark in it | The ink engine draws them too. Frame around them with `--focus` and `--zoom`, or ask for a clean clip |

`new --force` starts the project again, so fix cuts first and frames after.

## Choices

- **Style.** `manga` (black ink and dot tone), `storyboard` (pencil on warm paper), `comic` (heavy ink and one spot colour, `--tint`). Clean, graphic footage inks best. Grainy or very dark live action is happiest as `storyboard`.
- **Format.** Landscape clips go above the page on a 4:5 canvas, vertical clips beside it on 1:1, square ones above it on 9:16. `--canvas` changes that. The clip is never cropped to fit; the page takes the space that is left.
- **Panels.** Three per page by default, `--panels 1` to `6`. `--right-to-left` for Japanese reading order.
- **Reveal.** `--reveal` brings panels in one at a time as the clip reaches them. Without it each page is there in full.
- **Logo.** Only the user's own, with `--logo`, over the clip. Add none by default.

## Pages from an image model

Read `references/image-models.md` first. In short: `guide` writes a layout picture and a prompt for each page, the model redraws the layout, and `take` brings the result back and re-cuts its panels so the gutters are exact.

Tell the user how many images that is and what it costs, and get a yes, before you generate anything.

## Handing over

Give the user the film, and in two or three lines: how many pages, the style, which cuts you set by hand, and any page you think is weak. Say plainly whether the pages were drawn by the ink engine or by an image model, and which one.
