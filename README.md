<h1 align="center">manga-split</h1>

<p align="center">Your clip, and the manga page it could have come from, in one film. Made by your coding agent.</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-24292f?style=flat" alt="MIT License" /></a>
  &nbsp;
  <img src="https://img.shields.io/badge/agents-Claude%20Code%20%C2%B7%20Codex%20%C2%B7%20Cursor%20%C2%B7%20Gemini%20%C2%B7%20OpenCode-24292f?style=flat" alt="Works with Claude Code, Codex, Cursor, Gemini CLI and OpenCode" />
  &nbsp;
  <a href="https://github.com/Moh4696/manga-split/actions/workflows/check.yml"><img src="https://github.com/Moh4696/manga-split/actions/workflows/check.yml/badge.svg" alt="Checks" /></a>
</p>

<p align="center">
  <img src="examples/rally-manga.webp" alt="A cartoon rally race plays on top. Below it, black and white manga panels of the same moments appear one at a time, and the page changes on every cut" width="460" />
</p>

Send your agent a video and ask for "the manga page under it". It finds the cuts, picks the sharpest frame for each panel, lays out a page with slanted gutters, inks it, and builds a film where the page turns on the exact frame of every cut.

The pages above were drawn by the built-in ink engine. It runs on your machine with ffmpeg and costs nothing. If you want pages redrawn by an image model instead, manga-split prepares a layout and a prompt for each one and puts the results back in place.

<p align="center">
  <img src="examples/styles.webp" alt="The same page in three styles: manga with black ink and dot tone, comic with heavy ink and one yellow spot colour, and storyboard in soft pencil on warm paper" width="100%" />
</p>

<sub>One page, three styles: <code>manga</code>, <code>comic</code>, <code>storyboard</code>.</sub>

## Install

```bash
npx skills add Moh4696/manga-split
```

That uses the [`npx skills`](https://github.com/vercel-labs/skills) CLI (Node 22.20+). It installs for Claude Code, Codex, Cursor, Gemini CLI, OpenCode and dozens more. Start a new agent session afterwards.

<details>
<summary>Claude Code plugin</summary>

```
/plugin marketplace add Moh4696/manga-split
/plugin install manga-split@manga-split
```

</details>

<details>
<summary>Codex plugin</summary>

```bash
codex plugin marketplace add Moh4696/manga-split
codex plugin add manga-split@manga-split
```

</details>

<details>
<summary>Without Node</summary>

```bash
curl -fsSL https://raw.githubusercontent.com/Moh4696/manga-split/main/install.sh | bash
```

It clones the repo to `~/.manga-split` and links the skill into every agent it finds. Run it again to update; `--uninstall` removes it.

</details>

You also need Python 3.9 or newer and [ffmpeg](https://ffmpeg.org/download.html) 6 or newer. There are no Python packages to install.

## Use it

Ask your agent:

> Put a manga page under this video that changes on every cut.

> Make a pencil storyboard version of clip.mp4, four panels a page.

> Comic pages next to this vertical clip, pink as the spot colour, panels one at a time.

Or run it yourself:

```bash
git clone https://github.com/Moh4696/manga-split && cd manga-split/skills/manga-split
python3 scripts/msplit.py auto ~/clip.mp4 --reveal
```

That writes `clip-manga.mp4`, and a `clip-manga/` folder with the plan, the stills and the pages, so you can change one panel without starting over:

```bash
python3 scripts/msplit.py frame clip-manga --page 2 --panel 1 --at 3.4 --zoom 1.4
python3 scripts/msplit.py build clip-manga --reveal
```

## What you can change

| | |
| --- | --- |
| Style | `--style manga`, `storyboard` or `comic`, with `--tint` for the comic's spot colour |
| Format | Fits the clip by default: 4:5 for landscape, 1:1 for vertical, 9:16 for square. `--canvas 1:1` and so on to choose |
| Panels | `--panels 1` to `6`, `--slant` for the gutters, `--right-to-left` for Japanese reading order |
| Reveal | `--reveal` brings panels in one at a time as the clip reaches them |
| Pages | `--cuts 2.4,5.1` to set page changes yourself, `--shortest` and `--longest` for the pace |
| Logo | `--logo yours.png` over the clip. There is none by default |

<p align="center">
  <img src="examples/vertical-comic.webp" alt="A vertical clip of two rally cars on the left, and a tall comic page of three stacked panels in black, cream and pink on the right" width="420" />
</p>

<p align="center"><sub>A vertical clip gets its page beside it.</sub></p>

## How it works

- **Cuts.** Each frame is compared with its neighbours. Fast pans and flashes are not mistaken for cuts, and dissolves and fades are found too.
- **Panels.** The page is sliced with slanted lines, so gutters are always clean and panels never overlap. Pages vary, but the same clip always gives the same pages.
- **Ink.** Lines, dot tone, hatching and focus lines are ffmpeg filters. Clean, graphic footage inks best; grainy live action suits `storyboard`.
- **Image models.** Models are poor at page layout, so they are not asked to do it. They get a finished layout to redraw, and the result is cut to the same gutters afterwards. See [image-models.md](skills/manga-split/references/image-models.md).
- **Check.** Every build is read back, and fails if a page changes on the wrong frame.

More in [how-it-works.md](skills/manga-split/references/how-it-works.md).

## Please use your own clips

manga-split draws pages from the video you give it. Use footage you made or have the right to use. It is not for passing off someone else's film, or copying a published manga.

## Feedback

Open an issue or a pull request, or find me on X at [@exploraX_](https://x.com/exploraX_).

## Works well with

- [Cinematic Skill](https://github.com/Moh4696/cinematic-skill): narrated documentary-style films built from code.
- [Open 3D Skills](https://github.com/Moh4696/open-3d-skills): three.js scenes, scroll films and frame-exact recording.
- [Inkworks](https://github.com/Moh4696/inkworks-skill): interactive 3D "how it works" pages that look like an engineering drawing.

The demo footage is from [Halftone Rally](https://moh4696.github.io/halftone-rally/), a browser game by the same author.

## License

[MIT License](LICENSE) · Copyright (c) 2026 exploraX
