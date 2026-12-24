# Pages from an image model

The built-in ink engine traces the footage. An image model can redraw it, with real line weight and simplified backgrounds. The catch is that models are poor at page layout: asked for "three slanted panels" they invent a fourth, or bend the gutters. So manga-split does the layout itself and asks the model for one thing only, to redraw a picture it is given.

## The loop

```bash
python3 scripts/msplit.py guide clip-manga --style manga
```

For each page this writes, in `clip-manga/guides/`:

- `p01.png`, the page with the film frames already in their panels, padded to a shape most models can return;
- `p01.txt`, the prompt for it.

The command prints the shape to ask for (such as 3:2). For each page, give the model the PNG as its reference image and the text as its prompt, and ask for that shape at the largest size it offers. Any tool that edits or redraws an image from a reference will do. One image per page.

```bash
python3 scripts/msplit.py take clip-manga --page 1 result.png
```

`take` removes the padding, turns manga pages grey, and cuts the panels again along the exact gutters, so small drift in the model's borders disappears. The picture inside a panel is not moved. Use `--keep-gutters` to take the image as it is, or `--keep-colour` to leave its colours alone.

Pages you bring in are safe: `draw` skips them unless you name them with `--pages`. A film can mix both kinds, so it is fine to redraw only the pages that need it. Then `build` as usual.

## What to check on every page

Open the page next to its row in `overview.jpg`.

1. Same people, clothes, machines and place as the clip. Nobody new.
2. Each panel shows what the layout had in it, in the same spot. If the model moved things about, `take` will cut through them.
3. No lettering. Models love to add sound effects.
4. Greys and blacks only, for manga and storyboard.

If a page fails, change one thing and try again: a clearer frame (`frame --at`, then `guide --pages N`) helps more than a longer prompt. After two misses keep the ink engine's page for that one.

If the model's safety filter turns a page down, do not reword the prompt to slip past it. Choose calmer frames, or keep the ink engine's page, and tell the user.

## Cost

One image per page, plus retries. `new` prints the page count. State the number and the price of the tool you are using before you start, and wait for a yes. To spend less, raise `--shortest` so there are fewer pages, or send only the strongest two or three.
