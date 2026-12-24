#!/usr/bin/env python3
"""manga-split: your clip on one side, the manga page it could have come from on the other.

  msplit.py auto  clip.mp4            everything below in one go, with pages drawn for free
  msplit.py new   clip.mp4            find the shots, plan the pages, pull the stills
  msplit.py draw  PROJECT             draw the pages with the built-in ink engine
  msplit.py guide PROJECT             write a layout picture and a prompt per page for an image model
  msplit.py take  PROJECT --page 2 redrawn.png     bring a page from an image model back in
  msplit.py frame PROJECT --page 2 --panel 1 --at 3.4     change what a panel shows
  msplit.py build PROJECT             put clip and pages together, then check every page change

Needs Python 3.9+ and ffmpeg. Nothing else.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction

import ink
import media
import panels
import shots

OVERSAMPLE = 2          # pages are drawn at twice their size, then reduced, for clean line edges
RATIOS = {"1:1": 1, "5:4": 1.25, "4:3": 4 / 3, "3:2": 1.5, "16:9": 16 / 9, "21:9": 21 / 9,
          "4:5": 0.8, "3:4": 0.75, "2:3": 2 / 3, "9:16": 9 / 16}


# ---------------------------------------------------------------- project

def load(folder):
    path = os.path.join(folder, "project.json")
    if not os.path.isfile(path):
        raise SystemExit(f"{folder} is not a manga-split project (no project.json). Start one with: msplit.py new clip.mp4")
    with open(path, encoding="utf8") as f:
        return json.load(f)


def save(folder, project):
    with open(os.path.join(folder, "project.json"), "w", encoding="utf8") as f:
        json.dump(project, f, indent=1, ensure_ascii=False)


def even(x):
    return max(2, round(x / 2) * 2)


def place(canvas, width, clip_ratio, divider):
    """Boxes (x, y, w, h) for clip and page. The clip is never cropped to fit; the page takes what is left."""
    num, _, den = canvas.partition(":")
    try:
        ratio = float(num) / float(den)
    except (ValueError, ZeroDivisionError):
        raise SystemExit(f"--canvas is width:height, like 4:5 (got {canvas})")
    w = even(width or (1440 if ratio <= 1 else 1920))
    h = even(w / ratio)
    options = []
    clip_h = even(w / clip_ratio)
    if h - clip_h - divider >= h * 0.2:
        options.append(((0, 0, w, clip_h), (0, clip_h + divider, w, h - clip_h - divider)))
    clip_w = even(h * clip_ratio)
    if w - clip_w - divider >= w * 0.2:
        options.append(((0, 0, clip_w, h), (clip_w + divider, 0, w - clip_w - divider, h)))
    if not options:
        raise SystemExit(f"a {canvas} canvas leaves no room for a page next to this clip. Try --canvas 4:5, 1:1 or 9:16.")
    clip, page = max(options, key=lambda o: o[1][2] * o[1][3])
    return (w, h), clip, page


def best_canvas(ratio):
    return "4:5" if ratio >= 1.2 else "9:16" if ratio >= 0.9 else "1:1"


def chain_of(project):
    return media.base_chain(project["fps"], project["trim"])


def seconds(project, frame):
    return float(frame / Fraction(project["fps"]))


def polygons(project, page, scale=1):
    _, _, w, h = project["page_box"]
    gap = min(w, h)
    return panels.lay_out(w * scale, h * scale, page["tiers"], page["n"], gap * 0.022 * scale,
                          max(8, gap * 0.017) * scale, project["slant"], project["right_to_left"])


def only(project, text):
    if not text:
        return project["pages"]
    try:
        want = {int(x) for x in text.split(",")}
    except ValueError:
        raise SystemExit("--pages is a list of page numbers, like 2,5")
    missing = want - {p["n"] for p in project["pages"]}
    if missing:
        raise SystemExit(f"no page {', '.join(map(str, sorted(missing)))}; this project has {len(project['pages'])}")
    return [p for p in project["pages"] if p["n"] in want]


def in_parallel(work, items):
    with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as pool:
        return list(pool.map(work, items))


# ---------------------------------------------------------------- new

def cmd_new(a):
    clip = os.path.abspath(a.clip)
    info = media.describe(clip, a.fps)
    fps = Fraction(info["fps"])
    size = media.frame_size(clip, info["fps"])
    trim = None if a.keep_bars else media.find_bars(clip, info["fps"], size, info["seconds"])
    if trim:
        size = trim[2:]
    canvas, clip_box, page_box = place(a.canvas or best_canvas(size[0] / size[1]), a.width, size[0] / size[1], 6)

    small = shots.read_small(clip, media.base_chain(info["fps"], trim))
    total = len(small)
    if total < 8:
        raise SystemExit("this clip is too short to split")
    if a.cuts is None:
        cuts = shots.find_cuts(small, float(fps), a.sensitivity)
    else:
        try:
            cuts = {round(float(t) * fps): "hard" for t in a.cuts.split(",") if t.strip()}
        except ValueError:
            raise SystemExit("--cuts is a list of times in seconds, like 2.4,5.1 (or \"\" for none)")
    spans = shots.make_pages(total, cuts, float(fps), a.shortest, a.longest)

    folder = os.path.abspath(a.out or re.sub(r"[^\w.-]+", "-", os.path.splitext(os.path.basename(clip))[0]) + "-manga")
    if os.path.exists(os.path.join(folder, "project.json")) and not a.force:
        raise SystemExit(f"{folder} already holds a project. Use --out for another folder, or --force to replace it.")
    for name in ("stills", "pages"):
        os.makedirs(os.path.join(folder, name), exist_ok=True)

    project = {"clip": clip, "fps": info["fps"], "frames": total, "sound": info["sound"], "trim": trim,
               "clip_size": list(size), "canvas": list(canvas), "clip_box": list(clip_box), "page_box": list(page_box),
               "style": "manga", "tint": ink.TINT, "slant": a.slant, "right_to_left": a.right_to_left,
               "cuts": {str(k): v for k, v in cuts.items()}, "pages": []}

    wanted = []
    for start, end, _ in spans:
        wanted += shots.candidates(start, end, cuts, a.panels, float(fps))
    stills = shots.choose_stills(clip, chain_of(project), wanted)
    moves = [shots._distance(small[max(0, f - 1)], small[f]) * float(fps) / 30 for f, _ in stills]
    busy = max(4.0, sorted(moves)[int(len(moves) * 0.6)])

    ratio = page_box[2] / page_box[3]
    for n, (start, end, why) in enumerate(spans, 1):
        page = {"n": n, "start": start, "end": end, "why": why, "tiers": panels.pick_tiers(a.panels, ratio, n),
                "art": None, "panels": []}
        mine = range((n - 1) * a.panels, n * a.panels)
        fastest = max(mine, key=moves.__getitem__)
        shapes = polygons(project, page)
        # three views of one shot read better when one of them moves in: the smallest panel goes closer
        close = None
        if a.panels > 1 and not any(start < c < end for c in cuts):
            close = min(range(a.panels), key=lambda i: panels.area(shapes[i]))
        for i, (k, poly) in enumerate(zip(mine, shapes)):
            frame, look = stills[k]
            zoom = 1.45 if i == close else 1.0
            x0, y0, x1, y1 = panels.bounds(poly)
            _, _, cw, ch = ink.window(size, (x1 - x0, y1 - y0), (0.5, 0.5), zoom)
            page["panels"].append({
                "frame": frame, "mid": round(look["mid"], 3), "zoom": zoom,
                "focus": [round(shots.best_window(look["cols"], cw / size[0]), 3),
                          round(shots.best_window(look["rows"], ch / size[1]), 3)],
                "lines": k == fastest and moves[k] >= busy})
        project["pages"].append(page)
    pull_stills(folder, project)
    save(folder, project)
    overview(folder, project)

    print(f"project   {folder}")
    print(f"clip      {size[0]}x{size[1]} at {float(fps):g} fps, {seconds(project, total):.2f} s"
          + (", black bars trimmed" if trim else "") + ("" if info["sound"] else ", silent"))
    print(f"canvas    {canvas[0]}x{canvas[1]}, page {page_box[2]}x{page_box[3]} "
          + ("below" if page_box[1] else "beside") + " the clip")
    print(f"pages     {len(project['pages'])}")
    for p in project["pages"]:
        why = {"start": "clip starts", "hard": "cut", "soft": "dissolve, check it", "split": "long shot, no cut here"}[p["why"]]
        print(f"  {p['n']:>3}  {seconds(project, p['start']):6.2f} to {seconds(project, p['end']):6.2f} s  "
              f"panels at {', '.join('%.2f' % seconds(project, x['frame']) for x in p['panels'])}   {why}")
    print(f"look at   {os.path.join(folder, 'overview.jpg')} (one row per page, panels left to right)")
    return folder


def still_path(folder, page, k):
    return os.path.join(folder, "stills", f"p{page['n']:02d}-{k + 1}.png")


def pull_stills(folder, project, pages=None):
    """Write the chosen frame of every panel as a full-size PNG, in as few passes as possible."""
    jobs = {}
    for page in pages or project["pages"]:
        for k, panel in enumerate(page["panels"]):
            jobs.setdefault(panel["frame"], []).append(still_path(folder, page, k))
    frames = sorted(jobs)
    with tempfile.TemporaryDirectory() as tmp:
        for start in range(0, len(frames), 60):
            part = frames[start:start + 60]
            media.ffmpeg("-i", project["clip"], "-map", "0:v:0", "-vf", f"{chain_of(project)},{media.pick_filter(part)}",
                         "-r", 25, "-compression_level", 1, "-start_number", 0, os.path.join(tmp, "%04d.png"))
            for k, frame in enumerate(part):
                made = os.path.join(tmp, f"{k:04d}.png")
                if not os.path.exists(made):
                    raise SystemExit(f"could not read frame {frame} of the clip")
                for target in jobs[frame]:
                    shutil.copyfile(made, target)


def overview(folder, project):
    files = [still_path(folder, p, k) for p in project["pages"] for k in range(len(p["panels"]))]
    cols = len(project["pages"][0]["panels"])
    inputs = [x for f in files for x in ("-i", f)]
    cell = "scale=420:-2:flags=area,setsar=1"
    graph = ";".join(f"[{i}:v]{cell}[c{i}]" for i in range(len(files)))
    graph += ";" + "".join(f"[c{i}]" for i in range(len(files)))
    graph += f"concat=n={len(files)}:v=1,tile={cols}x{len(project['pages'])}:padding=8:margin=8:color=white"
    media.ffmpeg(*inputs, "-filter_complex", graph, "-frames:v", 1, "-q:v", 3, os.path.join(folder, "overview.jpg"))


# ---------------------------------------------------------------- pages

def write_mask(folder, name, data):
    path = os.path.join(folder, name)
    with open(path, "wb") as f:
        f.write(data)
    return path


def compose_page(folder, project, page, style, out):
    """Draw every panel of a page and set them into the slanted layout."""
    look = ink.STYLES[style]
    s = OVERSAMPLE
    _, _, w, h = project["page_box"]
    unit = min(w, h) / 900 * s                                       # render pixels per "finished pixel" of line art
    shapes = polygons(project, page, s)
    with tempfile.TemporaryDirectory() as tmp:
        edge = write_mask(tmp, "edge.pgm", panels.mask(shapes, w * s, h * s))
        inputs = ["-f", "lavfi", "-i", f"color=0x{look['paper']}:s={w * s}x{h * s}:r=25:d=0.04,format=gbrp",
                  "-f", "lavfi", "-i", f"color=0x{look['ink']}:s={w * s}x{h * s}:r=25:d=0.04,format=gbrp", "-i", edge]
        graph = "[0:v]format=gbrp[bg];[1:v]format=gbrp[black];[2:v]format=gray[em];[black][em]alphamerge[frame];[bg][frame]overlay=format=gbrp[v0]"
        for k, (shape, panel) in enumerate(zip(shapes, page["panels"])):
            hole = panels.inset(shape, look["border"] * unit)
            x0, y0, x1, y1 = panels.bounds(hole)
            x0, y0 = int(x0), int(y0)
            box = (even(x1 - x0 + 1), even(y1 - y0 + 1))
            art = os.path.join(tmp, f"art{k}.png")
            ink.draw(still_path(folder, page, k), art, project["clip_size"], box, unit, style,
                     dict(panel, tint=project["tint"]))
            cut = write_mask(tmp, f"hole{k}.pgm", panels.mask([hole], *box, x0, y0))
            i = 3 + 2 * k
            inputs += ["-i", art, "-i", cut]
            graph += (f";[{i}:v]format=gbrp[a{k}];[{i + 1}:v]format=gray[m{k}];[a{k}][m{k}]alphamerge[p{k}];"
                      f"[v{k}][p{k}]overlay={x0}:{y0}:format=gbrp[v{k + 1}]")
        graph += f";[v{len(shapes)}]scale={w}:{h}:flags=area,format=rgb24[out]"
        media.ffmpeg(*inputs, "-filter_complex", graph, "-map", "[out]", "-frames:v", 1, out)


def page_path(folder, page):
    return os.path.join(folder, "pages", f"p{page['n']:02d}.png")


def cmd_draw(a):
    folder = os.path.abspath(a.project)
    project = load(folder)
    if a.style:
        project["style"] = a.style
    if a.tint:
        ink._rgb(a.tint)
        project["tint"] = a.tint.lstrip("#")
    todo = only(project, a.pages)
    if not a.pages:                                                  # never paint over pages the user brought in
        todo = [p for p in todo if p["art"] != "taken"]
    in_parallel(lambda p: compose_page(folder, project, p, project["style"], page_path(folder, p)), todo)
    for page in todo:
        page["art"] = "drawn"
    save(folder, project)
    print(f"drew      {len(todo)} page(s) in the {project['style']} style, in {os.path.join(folder, 'pages')}")
    sheet(folder, project)


def sheet(folder, project):
    done = [p for p in project["pages"] if p["art"]]
    if not done:
        return
    cols = 2 if len(done) > 1 else 1
    inputs = [x for p in done for x in ("-i", page_path(folder, p))]
    graph = ";".join(f"[{i}:v]scale=960:-2:flags=area,setsar=1[c{i}]" for i in range(len(done)))
    graph += ";" + "".join(f"[c{i}]" for i in range(len(done)))
    graph += f"concat=n={len(done)}:v=1,tile={cols}x{-(-len(done) // cols)}:padding=16:margin=16:color=0x9aa0a6"
    path = os.path.join(folder, "pages.jpg")
    media.ffmpeg(*inputs, "-filter_complex", graph, "-frames:v", 1, "-q:v", 3, path)
    print(f"look at   {path} (left to right, top to bottom)")


# ---------------------------------------------------------------- image models

HANDS = {
    "manga": "Ink it like a printed manga page: confident black outlines that swell and taper, solid black for the deepest "
             "shadows, mechanical dot tone for the middle greys and bare white paper for the lights. Where something moves "
             "fast, let speed lines follow its direction. Ink and grey only, no colour.",
    "storyboard": "Draw it like a film storyboard: loose graphite pencil on warm white paper, quick construction lines left "
                  "visible, diagonal hatching for the shadows. Pencil grey only, no colour.",
    "comic": "Ink it like a printed comic: heavy brush outlines, large solid blacks, parallel hatching where light turns to "
             "shadow, on cream newsprint. One flat spot colour, #{tint}, for the middle tones, and no other colour.",
}


def cmd_guide(a):
    folder = os.path.abspath(a.project)
    project = load(folder)
    if a.style:
        project["style"] = a.style
    os.makedirs(os.path.join(folder, "guides"), exist_ok=True)
    _, _, w, h = project["page_box"]
    if a.ratio and a.ratio not in RATIOS:
        raise SystemExit("--ratio must be one of " + ", ".join(RATIOS))
    name = a.ratio or min(RATIOS, key=lambda r: abs(RATIOS[r] / (w / h) - 1))
    # pad the page to a shape image models can return; `take` cuts the same padding off again
    gw, gh = (w, even(w / RATIOS[name])) if w / h > RATIOS[name] else (even(h * RATIOS[name]), h)
    project["guide"] = {"ratio": name, "size": [gw, gh], "page_at": [(gw - w) // 2, (gh - h) // 2]}
    todo = only(project, a.pages)

    def one(page):
        base = os.path.join(folder, "guides", f"p{page['n']:02d}")
        with tempfile.TemporaryDirectory() as tmp:
            flat = os.path.join(tmp, "page.png")
            compose_page(folder, project, page, "photo", flat)
            x, y = project["guide"]["page_at"]
            media.ffmpeg("-i", flat, "-vf", f"pad={gw}:{gh}:{x}:{y}:white", "-frames:v", 1, base + ".png")
        count = len(page["panels"])
        with open(base + ".txt", "w", encoding="utf8") as f:
            f.write(
                f"Redraw the attached page by hand. It is a layout: {count} film frames already sitting in their "
                f"panel{'s' if count > 1 else ''}. Treat it as the pencil rough for a finished page.\n\n"
                "Keep the page as it is laid out. Every panel keeps its slanted shape, its black border and its place, the "
                "gutters stay white, and whatever is in a panel stays where it is and as large as it is.\n\n"
                f"{HANDS[project['style']].replace('{tint}', project['tint'])}\n\n"
                "The people, faces, clothes, machines and places have to stay the ones in the layout, so a reader would "
                "recognise them. Draw what is there and add nothing. The page carries no lettering at all: leave out "
                "balloons, sound words, captions, signatures and logos, and keep signs blank.\n")
    in_parallel(one, todo)
    save(folder, project)
    print(f"guides    {len(todo)} layout(s) and prompt(s) in {os.path.join(folder, 'guides')}")
    print(f"ask for   one {name} image per page, with pNN.png as the reference and pNN.txt as the prompt")
    print(f"then      msplit.py take \"{folder}\" --page N result.png")


def cmd_take(a):
    folder = os.path.abspath(a.project)
    project = load(folder)
    page = only(project, str(a.page))[0]
    if not os.path.isfile(a.image):
        raise SystemExit(f"no such image: {a.image}")
    _, _, w, h = project["page_box"]
    guide = project.get("guide") or {"size": [w, h], "page_at": [0, 0]}
    gw, gh = guide["size"]
    x, y = guide["page_at"]
    head = media.ffmpeg("-i", a.image, "-frames:v", 1, "-f", "image2pipe", "-c:v", "ppm", "-")[:40].split()
    got = int(head[1]) / int(head[2])
    if abs(got / (gw / gh) - 1) > 0.06:
        print(f"warning   the image is {got:.2f}:1 but the layout is {gw / gh:.2f}:1, so its edges are cropped. "
              f"Ask the model for {guide.get('ratio', 'the same shape')}.")
    look = ink.STYLES[project["style"]]
    s = OVERSAMPLE
    fit = (f"scale={gw * s}:{gh * s}:force_original_aspect_ratio=increase:flags=lanczos,crop={gw * s}:{gh * s},"
           f"crop={w * s}:{h * s}:{x * s}:{y * s},setsar=1")
    if project["style"] == "manga" and not a.keep_colour:
        fit += ",format=gray,lut=y='clip((val-10)*255/235,0,255)'"
    if a.keep_gutters:
        media.ffmpeg("-i", a.image, "-vf", f"{fit},scale={w}:{h}:flags=area,format=rgb24", "-frames:v", 1, page_path(folder, page))
    else:
        unit = min(w, h) / 900 * s
        shapes = polygons(project, page, s)
        with tempfile.TemporaryDirectory() as tmp:
            edge = write_mask(tmp, "edge.pgm", panels.mask(shapes, w * s, h * s))
            hole = write_mask(tmp, "hole.pgm", panels.mask([panels.inset(p, look["border"] * unit) for p in shapes], w * s, h * s))
            media.ffmpeg("-f", "lavfi", "-i", f"color=0x{look['paper']}:s={w * s}x{h * s}:r=25:d=0.04,format=gbrp",
                         "-f", "lavfi", "-i", f"color=0x{look['ink']}:s={w * s}x{h * s}:r=25:d=0.04,format=gbrp",
                         "-i", edge, "-i", a.image, "-i", hole, "-filter_complex",
                         "[0:v]format=gbrp[bg];[1:v]format=gbrp[black];[2:v]format=gray[em];[black][em]alphamerge[frame];"
                         f"[bg][frame]overlay=format=gbrp[v];[3:v]{fit},format=gbrp[art];[4:v]format=gray[hm];[art][hm]alphamerge[in];"
                         f"[v][in]overlay=format=gbrp,scale={w}:{h}:flags=area,format=rgb24[out]",
                         "-map", "[out]", "-frames:v", 1, page_path(folder, page))
    page["art"] = "taken"
    save(folder, project)
    print(f"page {page['n']}    now uses {os.path.basename(a.image)}"
          + ("" if a.keep_gutters else ", with its gutters and borders cut clean"))
    sheet(folder, project)


def cmd_frame(a):
    folder = os.path.abspath(a.project)
    project = load(folder)
    page = only(project, str(a.page))[0]
    if not 1 <= a.panel <= len(page["panels"]):
        raise SystemExit(f"page {a.page} has panels 1 to {len(page['panels'])}")
    panel = page["panels"][a.panel - 1]
    if a.at is not None:
        frame = round(a.at * Fraction(project["fps"]))
        if not 0 <= frame < project["frames"]:
            raise SystemExit(f"the clip runs from 0 to {seconds(project, project['frames']):.2f} s")
        if not page["start"] <= frame < page["end"]:
            print(f"note      {a.at} s is outside page {a.page} "
                  f"({seconds(project, page['start']):.2f} to {seconds(project, page['end']):.2f} s)")
        panel["frame"] = frame
        buf = next(media.stream_frames(project["clip"], f"{chain_of(project)},{media.pick_filter([frame])}", shots.LOOK))
        panel["mid"] = round(shots.study(buf)["mid"], 3)
    if a.focus:
        try:
            fx, fy = (min(max(float(v), 0), 1) for v in a.focus.split(","))
        except ValueError:
            raise SystemExit("--focus is two numbers from 0 to 1: across,down (0.5,0.5 is the middle)")
        panel["focus"] = [fx, fy]
    if a.zoom:
        panel["zoom"] = max(1.0, a.zoom)
    if a.lines:
        panel["lines"] = a.lines == "on"
    if a.at is not None:
        pull_stills(folder, project, [page])
        overview(folder, project)
    compose_page(folder, project, page, project["style"], page_path(folder, page))
    page["art"] = "drawn"
    save(folder, project)
    print(f"redrew    page {page['n']}: {page_path(folder, page)}")


# ---------------------------------------------------------------- build

def states(folder, project, reveal, tmp):
    """The page pictures in order, as (file, frames). With `reveal`, panels arrive one at a time."""
    if not reveal:
        return [(page_path(folder, p), p["end"] - p["start"]) for p in project["pages"]]
    _, _, w, h = project["page_box"]
    look = ink.STYLES[project["style"]]
    jobs = []
    for page in project["pages"]:
        shapes = polygons(project, page)
        length, count = page["end"] - page["start"], len(shapes)
        edges = [round(length * 0.72 * k / count) for k in range(count)] + [length]     # the last panel holds longer
        for k in range(count):
            jobs.append((page, shapes[k + 1:], edges[k + 1] - edges[k], os.path.join(tmp, f"{page['n']:03d}-{k}.png")))

    def one(job):
        page, hidden, _, out = job
        if not hidden:
            shutil.copyfile(page_path(folder, page), out)
            return
        cover = write_mask(tmp, os.path.basename(out)[:-4] + ".pgm", panels.mask(hidden, w, h))
        media.ffmpeg("-i", page_path(folder, page), "-f", "lavfi", "-i", f"color=0x{look['paper']}:s={w}x{h}:r=25:d=0.04,format=gbrp",
                     "-i", cover, "-filter_complex",
                     "[1:v]format=gbrp[p];[2:v]format=gray,dilation,dilation[m];[p][m]alphamerge[c];[0:v]format=gbrp[a];"
                     "[a][c]overlay=format=gbrp,format=rgb24[out]", "-map", "[out]", "-frames:v", 1, out)
    in_parallel(one, jobs)
    return [(out, length) for _, _, length, out in jobs if length > 0]


def cmd_build(a):
    folder = os.path.abspath(a.project)
    project = load(folder)
    blank = [str(p["n"]) for p in project["pages"] if not p["art"] or not os.path.exists(page_path(folder, p))]
    if blank:
        raise SystemExit(f"page {', '.join(blank)} not drawn yet. Run: msplit.py draw \"{folder}\"")
    out = os.path.abspath(a.out or folder + ".mp4")
    if not a.out and out == project["clip"]:                         # the project folder is named like the clip
        out = folder + "-film.mp4"
    if out == project["clip"]:
        raise SystemExit("--out would overwrite your clip")
    if a.logo and not os.path.isfile(a.logo):
        raise SystemExit(f"no such logo: {a.logo}")
    (cw, ch), (vx, vy, vw, vh), (px, py, pw, ph) = project["canvas"], project["clip_box"], project["page_box"]
    rate = Fraction(project["fps"])
    # one tick per frame and frame N at tick N: no rounding, so a page can never arrive a frame late
    colour = "out_color_matrix=bt709:out_range=tv,format=yuv420p"
    count = f"settb={rate.denominator}/{rate.numerator},setpts=N"
    with tempfile.TemporaryDirectory() as tmp:
        track = states(folder, project, a.reveal, tmp)
        inputs = ["-i", project["clip"]] + [x for f, _ in track for x in ("-i", f)]
        graph = f"[0:v:0]{chain_of(project)},scale={vw}:{vh}:flags=lanczos:{colour},pad={cw}:{ch}:{vx}:{vy}:black,{count}[base]"
        for i, (_, length) in enumerate(track, 1):
            graph += (f";[{i}:v]scale={colour},setsar=1,loop=loop={length - 1}:size=1,trim=end_frame={length},"
                      f"{count}[s{i}]")
        graph += ";" + "".join(f"[s{i}]" for i in range(1, len(track) + 1)) + f"concat=n={len(track)}:v=1,{count}[pages]"
        graph += f";[base][pages]overlay={px}:{py}:eof_action=repeat[both]"
        last = "both"
        if a.logo:
            inputs += ["-i", a.logo]
            wide, gap = even(vw * a.logo_size / 100), round(min(vw, vh) * 0.035)
            x = vx + gap if "left" in a.logo_at else f"{vx + vw - gap}-w"
            y = vy + gap if "top" in a.logo_at else f"{vy + vh - gap}-h"
            graph += f";[{len(track) + 1}:v]format=rgba,scale={wide}:-2:flags=lanczos:{colour.replace('yuv', 'yuva')}[logo];[both][logo]overlay={x}:{y}[named]"
            last = "named"
        graph += f";[{last}]format=yuv420p[out]"
        script = os.path.join(tmp, "graph.txt")                      # long clips make graphs too long for a command line
        with open(script, "w", encoding="utf8") as f:
            f.write(graph)
        sound = ["-map", "0:a:0", "-c:a", "aac", "-b:a", "192k"] if project["sound"] and not a.silent else []
        length = project["frames"]
        media.ffmpeg(*inputs, *graph_file(script), "-map", "[out]", *sound, "-r", project["fps"], "-frames:v", length,
                     "-t", f"{seconds(project, length):.5f}", "-c:v", "libx264", "-preset", a.preset, "-crf", a.quality,
                     "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart", out)
        problems = verify(out, project, track)
    mb = os.path.getsize(out) / 1e6
    print(f"built     {out}")
    print(f"          {cw}x{ch}, {seconds(project, project['frames']):.2f} s, {mb:.1f} MB, " + ("sound kept" if sound else "silent"))
    if problems:
        raise SystemExit("check failed:\n  " + "\n  ".join(problems))
    print(f"checked   {project['frames']} frames, {len(track)} page picture(s), every change on its exact frame")
    return out


def graph_file(path):
    """ffmpeg 7 replaced -filter_complex_script with -/filter_complex, and 8 removed the old name."""
    text = subprocess.run([media.tool("ffmpeg"), "-version"], stdout=subprocess.PIPE).stdout.decode("utf8", "replace")
    found = re.match(r"ffmpeg version n?(\d+)\.", text)
    return ["-filter_complex_script" if found and int(found.group(1)) < 7 else "-/filter_complex", path]


def verify(out, project, track):
    """Read the finished film back: right length, and the right page on the first and last frame of each stretch."""
    count = subprocess.run([media.tool("ffprobe"), "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                            "stream=nb_read_packets", "-of", "csv=p=0", out], stdout=subprocess.PIPE).stdout.decode().strip().strip(",")
    problems = []
    if count != str(project["frames"]):
        problems.append(f"the film has {count} frames, the clip has {project['frames']}")
    x, y, w, h = project["page_box"]
    size = (96, 96)
    expected = [next(media.stream_frames(f, "null", size)) for f, _ in track]
    asks, at = [], 0
    for i, (_, length) in enumerate(track):
        asks += [(at, i), (at + length - 1, i)]
        at += length
    frames = sorted({f for f, _ in asks})
    seen = {}
    for start in range(0, len(frames), 60):
        part = frames[start:start + 60]
        seen.update(zip(part, media.stream_frames(out, f"crop={w}:{h}:{x}:{y},{media.pick_filter(part)}", size)))
    for frame, i in asks:
        if frame not in seen:
            problems.append(f"frame {frame} is missing")
            continue
        gaps = [shots._distance(seen[frame], e) for e in expected]
        if gaps[i] > min(gaps) + 0.5 or gaps[i] > 8:
            problems.append(f"frame {frame} shows page picture {gaps.index(min(gaps)) + 1}, not {i + 1}")
    return problems


def cmd_auto(a):
    folder = cmd_new(a)
    cmd_draw(argparse.Namespace(project=folder, style=a.style, tint=a.tint, pages=None))
    a.project, a.out = folder, a.film
    cmd_build(a)


# ---------------------------------------------------------------- command line

def main():
    top = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = top.add_subparsers(dest="command", required=True, metavar="command")
    styles = [s for s in ink.STYLES if s != "photo"]

    def planning(p):
        p.add_argument("clip")
        p.add_argument("--out", help="project folder (default: <clip>-manga here)")
        p.add_argument("--canvas", help="width:height of the film, such as 4:5, 1:1, 9:16, 16:9 (default: fits the clip)")
        p.add_argument("--width", type=int, help="width of the film in pixels")
        p.add_argument("--panels", type=int, default=3, choices=range(1, 7), help="panels per page (default 3)")
        p.add_argument("--cuts", help='page changes in seconds, such as 2.4,5.1 ("" for none) instead of finding them')
        p.add_argument("--sensitivity", type=float, default=1.0, help="above 1 finds more cuts, below 1 fewer")
        p.add_argument("--shortest", type=float, default=1.6, help="shortest page in seconds")
        p.add_argument("--longest", type=float, default=5.0, help="longest page in seconds; longer shots get several")
        p.add_argument("--slant", type=float, default=7.0, help="lean of the gutters in degrees, 0 for straight")
        p.add_argument("--right-to-left", action="store_true", help="read panels right to left, as in Japan")
        p.add_argument("--fps", help="work at this frame rate instead of the clip's own")
        p.add_argument("--keep-bars", action="store_true", help="leave black bars in the picture")
        p.add_argument("--force", action="store_true", help="replace a project that is already there")

    def inking(p):
        p.add_argument("--style", choices=styles, help="manga (default), storyboard or comic")
        p.add_argument("--tint", help="spot colour of the comic style, such as f2b632")

    def filming(p):
        p.add_argument("--reveal", action="store_true", help="panels appear one at a time as the clip reaches them")
        p.add_argument("--logo", help="your own logo, a PNG, laid over the clip")
        p.add_argument("--logo-at", default="top-right", choices=["top-left", "top-right", "bottom-left", "bottom-right"])
        p.add_argument("--logo-size", type=float, default=16, help="logo width as a percentage of the clip's width")
        p.add_argument("--silent", action="store_true", help="drop the sound")
        p.add_argument("--quality", type=int, default=18, help="x264 CRF, lower is better (default 18)")
        p.add_argument("--preset", default="medium", help="x264 preset (default medium)")

    p = sub.add_parser("auto", help="plan, draw and build in one go")
    planning(p); inking(p); filming(p)
    p.add_argument("--film", help="name of the finished film")
    p.set_defaults(run=cmd_auto)
    p = sub.add_parser("new", help="find shots, plan pages, pull stills")
    planning(p)
    p.set_defaults(run=cmd_new)
    p = sub.add_parser("draw", help="draw pages with the built-in ink engine")
    p.add_argument("project"); inking(p)
    p.add_argument("--pages", help="only these, such as 2,5")
    p.set_defaults(run=cmd_draw)
    p = sub.add_parser("guide", help="layouts and prompts for an image model")
    p.add_argument("project")
    p.add_argument("--style", choices=styles)
    p.add_argument("--pages", help="only these, such as 2,5")
    p.add_argument("--ratio", help="shape to ask for (default: the nearest common one)")
    p.set_defaults(run=cmd_guide)
    p = sub.add_parser("take", help="use a page an image model drew")
    p.add_argument("project"); p.add_argument("image")
    p.add_argument("--page", type=int, required=True)
    p.add_argument("--keep-gutters", action="store_true", help="use the image as it is, without re-cutting the panels")
    p.add_argument("--keep-colour", action="store_true", help="do not turn a manga page grey")
    p.set_defaults(run=cmd_take)
    p = sub.add_parser("frame", help="change what one panel shows, and redraw its page")
    p.add_argument("project")
    p.add_argument("--page", type=int, required=True); p.add_argument("--panel", type=int, required=True)
    p.add_argument("--at", type=float, help="moment of the clip, in seconds")
    p.add_argument("--focus", help="what to centre on: across,down from 0 to 1")
    p.add_argument("--zoom", type=float, help="1 fills the panel, 1.5 goes closer")
    p.add_argument("--lines", choices=["on", "off"], help="focus lines in the manga style")
    p.set_defaults(run=cmd_frame)
    p = sub.add_parser("build", help="make the film and check it")
    p.add_argument("project"); filming(p)
    p.add_argument("--out", help="name of the finished film")
    p.set_defaults(run=cmd_build)

    a = top.parse_args()
    try:
        a.run(a)
    except (media.MediaError, ValueError) as e:
        raise SystemExit(str(e))


if __name__ == "__main__":
    main()
