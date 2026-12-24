# How it works

Read this when you want to change the code or the look.

| File | Job |
| --- | --- |
| `scripts/msplit.py` | The command line, the project file, page composition, the film and its check |
| `scripts/shots.py` | Cuts, pages, and which frame each panel shows |
| `scripts/panels.py` | Page geometry and masks |
| `scripts/ink.py` | The three drawing styles, as ffmpeg filter graphs |
| `scripts/media.py` | Running ffmpeg, reading frames, black bars |

**Frame numbers are the only clock.** The clip is read at one constant rate in every pass (`base_chain`), so frame 312 is the same picture when cuts are found, when stills are pulled and when the film is made. In the film graph each frame is one tick. Seconds appear only on the command line.

**Cuts.** Frames are compared at 64x36. A hard cut has to stand well above the change going on around it, which keeps fast pans out. If the old picture returns within a fifth of a second it was a flash. Dissolves are found as a large change across 1.2 seconds between two calm ends, and only count if the halfway frame looks like a mix of both pictures, or like neither (a fade through black).

**Panels.** A page is a rectangle that gets sliced: first into rows, then each row into panels, with a slanted line and a gutter per slice. Every panel is a convex polygon, so panels cannot overlap. Sizes and lean depend on the page number, so pages differ but the same project always gives the same pages.

**Stills.** Five frames compete for each panel, away from cuts, and the crispest wins. The crop goes to the part of the frame with the most detail, with a pull towards the middle. When all panels come from one shot, the smallest moves in closer.

**Ink.** Lines are where a fine blur is darker than a broad one. Manga greys snap to two sheets of dots, as printed tone does, and thin white lines are kept inside the blacks so dark shapes stay readable. Exposure is evened out first from the frame's middle grey. Lengths scale with the page, so a small film has the same look.

**`project.json`** holds everything and can be edited by hand: `pages[].panels[]` has `frame`, `focus`, `zoom`, `lines` and `mid` (the middle grey used for exposure; lower means the drawing is brightened more). Run `draw` afterwards. If you change `frame` by hand, use the `frame` command instead so the still is pulled again.

**Tests.** `python3 tests/test_msplit.py` in the repo makes clips with known cuts, builds films from them and checks frames, colours and sizes.
