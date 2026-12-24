#!/usr/bin/env python3
"""Builds small clips whose cuts are known, runs the real command line on them, and checks the films.

  python3 tests/test_msplit.py            everything, a few at a time
  python3 tests/test_msplit.py cuts tall  only these
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "skills", "manga-split", "scripts")
sys.path.insert(0, SCRIPTS)
sys.dont_write_bytecode = True
import media     # noqa: E402
import panels    # noqa: E402

TMP = tempfile.mkdtemp(prefix="manga-split-test-")
FPS = 24


def cli(*args, ok=True):
    done = subprocess.run([sys.executable, os.path.join(SCRIPTS, "msplit.py"), *map(str, args)],
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, cwd=TMP)
    text = done.stdout.decode("utf8", "replace")
    assert (done.returncode == 0) == ok, f"exit {done.returncode} from {' '.join(map(str, args))}\n{text}"
    assert "Traceback" not in text, text
    return text


def shot(kind, seconds, size):
    """A few pictures that differ in shape and tone, each with movement in it."""
    w, h = size
    move = {
        "sky": f"gradients=s={w}x{h}:c0=0x9fd3ff:c1=0x20405c:x0=0:y0=0:x1={w}:y1={h}:speed=0.01:r={FPS}:d={seconds},"
               f"drawbox=x='{w // 8}+t*30':y={h // 2}:w={w // 5}:h={h // 4}:color=0xff7a3c:t=fill",
        "grid": f"color=0xf2e6cc:s={w}x{h}:r={FPS}:d={seconds},drawgrid=w={w // 9}:h={h // 6}:t=6:c=0x283040,"
                f"drawbox=x={w // 3}:y='{h // 4}+t*20':w={w // 4}:h={h // 3}:color=0x1b7f5c:t=fill",
        "night": f"color=0x101828:s={w}x{h}:r={FPS}:d={seconds},"
                 f"drawbox=x='{w // 2}-t*25':y={h // 3}:w={w // 6}:h={h // 3}:color=0xe9d27a:t=fill",
    }[kind]
    return move


def clip(name, shots, size=(640, 360), after="null", sound=True, extra=()):
    """Join shots into one clip. Returns its path and the frames where shots change."""
    path = os.path.join(TMP, name + ".mp4")
    graph = ";".join(f"{shot(kind, sec, size)},format=yuv420p,setsar=1,trim=end_frame={round(sec * FPS)}[s{i}]"
                     for i, (kind, sec) in enumerate(shots))
    graph += ";" + "".join(f"[s{i}]" for i in range(len(shots))) + f"concat=n={len(shots)}:v=1,{after}[v]"
    total = sum(sec for _, sec in shots)
    tone = ["-f", "lavfi", "-i", f"sine=f=330:d={total}", "-map", "0:a", "-c:a", "aac"] if sound else []
    media.ffmpeg(*tone[:4], "-filter_complex", graph, "-map", "[v]", *tone[4:], "-c:v", "libx264", "-preset", "veryfast",
                 "-crf", 16, "-pix_fmt", "yuv420p", *extra, path)
    at, marks = 0, []
    for _, sec in shots[:-1]:
        at += round(sec * FPS)
        marks.append(at)
    return path, marks


def project(folder):
    with open(os.path.join(folder, "project.json"), encoding="utf8") as f:
        return json.load(f)


def probe(path):
    out = subprocess.run([media.tool("ffprobe"), "-v", "error", "-show_entries", "stream=codec_type,width,height,nb_frames",
                          "-of", "json", path], stdout=subprocess.PIPE).stdout
    streams = json.loads(out)["streams"]
    video = next(s for s in streams if s["codec_type"] == "video")
    return video["width"], video["height"], int(video["nb_frames"]), any(s["codec_type"] == "audio" for s in streams)


THREE = [("sky", 2.5), ("grid", 2.0), ("night", 2.5)]


def test_cuts():
    """Hard cuts land on their exact frame, and `auto` makes a checked film with sound."""
    path, marks = clip("cuts", THREE)
    text = cli("auto", path, "--out", TMP + "/cuts", "--width", 720, "--preset", "veryfast")
    p = project(TMP + "/cuts")
    assert [int(k) for k in p["cuts"]] == marks, (p["cuts"], marks)
    assert [q["start"] for q in p["pages"]] == [0] + marks
    assert "every change on its exact frame" in text, text
    assert probe(TMP + "/cuts-film.mp4") == (720, 900, 168, True)


def test_flash():
    """A two-frame white flash is not a cut."""
    path, marks = clip("flash", [("sky", 3), ("grid", 3)],
                       after=f"drawbox=c=white:t=fill:enable='between(n,{FPS},{FPS + 1})'")
    cli("new", path, "--out", TMP + "/flash")
    assert [int(k) for k in project(TMP + "/flash")["cuts"]] == marks, project(TMP + "/flash")["cuts"]


def test_dissolve():
    """A one-second dissolve is found once, near its middle, and marked soft."""
    path = os.path.join(TMP, "dissolve.mp4")
    media.ffmpeg("-filter_complex", f"{shot('sky', 3, (640, 360))},format=yuv420p,setsar=1,settb=1/{FPS}[a];"
                 f"{shot('night', 3, (640, 360))},format=yuv420p,setsar=1,settb=1/{FPS}[b];"
                 "[a][b]xfade=duration=1:offset=2[v]", "-map", "[v]", "-c:v", "libx264", "-preset", "veryfast", path)
    cli("new", path, "--out", TMP + "/dissolve")
    cuts = project(TMP + "/dissolve")["cuts"]
    assert list(cuts.values()) == ["soft"], cuts
    assert abs(int(list(cuts)[0]) - 2.5 * FPS) <= FPS * 0.35, cuts


def test_fade():
    """A fade through black between two shots is found too."""
    path, _ = clip("fade", [("sky", 3), ("grid", 3)], after=f"fade=out:{int(2.5 * FPS)}:12,fade=in:{3 * FPS}:12:enable='gte(n,{3 * FPS})'")
    cli("new", path, "--out", TMP + "/fade")
    cuts = project(TMP + "/fade")["cuts"]
    assert len(cuts) == 1 and abs(int(list(cuts)[0]) - 3 * FPS) <= FPS * 0.3, cuts


def test_pan():
    """A fast pan over a busy picture has no cuts in it; one long shot is shared by several pages."""
    path = os.path.join(TMP, "pan.mp4")
    media.ffmpeg("-f", "lavfi", "-i", f"testsrc2=s=1920x360:r={FPS}:d=8", "-vf", "crop=640:360:'(iw-640)*(0.5-0.5*cos(t*1.6))':0",
                 "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", path)
    cli("new", path, "--out", TMP + "/pan", "--longest", 3)
    p = project(TMP + "/pan")
    assert p["cuts"] == {}, p["cuts"]
    assert [q["why"] for q in p["pages"]] == ["start", "split", "split"], p["pages"]


def test_bars():
    """Baked-in black bars go; a dark shot is not mistaken for bars."""
    path, _ = clip("bars", THREE, after="scale=640:270,setsar=1,pad=640:360:0:45:black")
    cli("new", path, "--out", TMP + "/bars")
    x, y, w, h = project(TMP + "/bars")["trim"]
    assert x == 0 and w == 640 and 45 <= y <= 49 and 262 <= h <= 270, (x, y, w, h)
    cli("new", path, "--out", TMP + "/bars-kept", "--keep-bars")
    assert project(TMP + "/bars-kept")["trim"] is None


def test_tall():
    """A vertical clip puts the page beside it; panels can arrive one by one, with a logo and no sound."""
    path, marks = clip("tall", THREE, size=(360, 640))
    logo = os.path.join(TMP, "logo.png")
    media.ffmpeg("-f", "lavfi", "-i", "color=0xff0044:s=200x60,format=rgba", "-frames:v", 1, logo)
    cli("auto", path, "--out", TMP + "/tall", "--width", 720, "--style", "storyboard", "--panels", 4, "--reveal",
        "--right-to-left", "--logo", logo, "--logo-at", "bottom-left", "--silent", "--preset", "veryfast")
    p = project(TMP + "/tall")
    assert p["page_box"][0] > 0 and p["page_box"][1] == 0
    assert probe(TMP + "/tall-film.mp4") == (720, 720, 168, False)
    frame = media.ffmpeg("-i", TMP + "/tall-film.mp4", "-vf", "crop=8:8:40:692,scale=1:1:in_color_matrix=bt709,format=rgb24", "-frames:v", 1, "-f", "rawvideo", "-")
    assert frame[0] > 240 and frame[1] < 14 and abs(frame[2] - 0x44) < 14, tuple(frame)


def test_sixty():
    """At 60 fps the stills are the frames we asked for, and every page still changes on time."""
    path = os.path.join(TMP, "sixty.mp4")
    media.ffmpeg("-filter_complex", f"color=black:s=320x180:r=60:d=4,geq=lum='16+mod(N,120)*1.8':cb=128:cr=128,"
                 "drawbox=x=100:y=40:w=90:h=90:color=white:t=3[v]", "-map", "[v]", "-c:v", "libx264", "-crf", 8, "-pix_fmt", "yuv420p", path)
    text = cli("auto", path, "--out", TMP + "/sixty", "--cuts", "2", "--reveal", "--width", 480, "--preset", "veryfast")
    assert "every change on its exact frame" in text, text
    for page in project(TMP + "/sixty")["pages"]:
        for k, panel in enumerate(page["panels"], 1):
            got = media.ffmpeg("-i", f"{TMP}/sixty/stills/p{page['n']:02d}-{k}.png", "-vf", "crop=20:20:4:4,scale=1:1,format=gray",
                               "-f", "rawvideo", "-")[0]
            want = panel["frame"] % 120 * 1.8 * 255 / 219
            assert abs(got - want) < 5, (page["n"], k, panel["frame"], got, want)


def test_square():
    """A square, silent clip in the comic style."""
    path, _ = clip("square", THREE, size=(480, 480), sound=False)
    cli("auto", path, "--out", TMP + "/square", "--width", 540, "--style", "comic", "--tint", "3aa0d8", "--panels", 2, "--preset", "veryfast")
    assert probe(TMP + "/square-film.mp4") == (540, 960, 168, False)
    # the finished film keeps the colours it was given: cream margin on the page, the clip's own orange on top
    margin = media.ffmpeg("-i", TMP + "/square-film.mp4", "-vf", "crop=200:4:100:548,scale=1:1:in_color_matrix=bt709,format=rgb24",
                          "-frames:v", 1, "-f", "rawvideo", "-")
    assert all(abs(a - b) < 7 for a, b in zip(margin, (0xf5, 0xec, 0xd7))), tuple(margin)


def test_rotated():
    """Phone clips store a rotation; the picture must be measured after it is applied."""
    path, _ = clip("flat", THREE)
    turned = os.path.join(TMP, "turned.mp4")
    media.ffmpeg("-display_rotation", 90, "-i", path, "-c", "copy", turned)
    cli("new", turned, "--out", TMP + "/turned")
    assert project(TMP + "/turned")["clip_size"] == [360, 640]


def test_model_pages():
    """Guides are padded to a shape image models return, and a returned page is cut back to our panels."""
    path, _ = clip("model", THREE)
    folder = TMP + "/model"
    cli("new", path, "--out", folder, "--width", 720)
    cli("guide", folder, "--style", "manga")
    p = project(folder)
    size = media.frame_size(folder + "/guides/p01.png", "25/1")
    assert abs(size[0] / size[1] - 1.5) < 0.02 and p["guide"]["ratio"] == "3:2", (size, p["guide"])
    prompt = open(folder + "/guides/p01.txt", encoding="utf8").read()
    assert "3 film frames" in prompt and "{" not in prompt
    # stand in for the model: the guide, tinted, at another size
    back = os.path.join(TMP, "back.png")
    media.ffmpeg("-i", folder + "/guides/p02.png", "-vf", "scale=1536:1024,eq=contrast=1.3,colorbalance=rm=0.4", back)
    cli("take", folder, "--page", 2, back)
    x, y, w, h = p["page_box"]
    raw = media.ffmpeg("-i", folder + "/pages/p02.png", "-f", "rawvideo", "-pix_fmt", "rgb24", "-")
    assert len(raw) == w * h * 3
    tint = max(abs(r - g) + abs(g - b) for r, g, b in zip(raw[0::3], raw[1::3], raw[2::3]))
    assert tint <= 4, f"a manga page should be grey (channels differ by {tint})"
    assert raw[:3] == b"\xff\xff\xff"
    before = raw
    cli("draw", folder)
    after = media.ffmpeg("-i", folder + "/pages/p02.png", "-f", "rawvideo", "-pix_fmt", "rgb24", "-")
    assert before == after, "draw must not paint over a page the user brought in"
    assert "every change on its exact frame" in cli("build", folder, "--preset", "veryfast")
    wide = os.path.join(TMP, "wide.png")
    media.ffmpeg("-i", back, "-vf", "scale=1600:600", wide)
    assert "warning" in cli("take", folder, "--page", 1, wide)


def test_mistakes():
    """Wrong input gets one clear sentence and a failing exit code, never a traceback."""
    path, _ = clip("mistakes", [("sky", 2), ("grid", 2)])
    folder = TMP + "/mistakes"
    assert "no such file" in cli("new", TMP + "/nothing.mp4", ok=False)
    assert "no room" in cli("new", path, "--canvas", "16:9", ok=False)
    cli("new", path, "--out", folder)
    assert "already holds" in cli("new", path, "--out", folder, ok=False)
    assert "not drawn yet" in cli("build", folder, ok=False)
    assert "no page 9" in cli("draw", folder, "--pages", 9, ok=False)
    assert "six hex" in cli("draw", folder, "--style", "comic", "--tint", "red", ok=False)
    cli("draw", folder)
    assert "overwrite" in cli("build", folder, "--out", path, ok=False)
    assert "redrew" in cli("frame", folder, "--page", 1, "--panel", 2, "--at", 1.5, "--focus", "0.3,0.5", "--zoom", 1.6, "--lines", "on")
    assert "panels 1 to 3" in cli("frame", folder, "--page", 1, "--panel", 7, ok=False)


def test_old_ffmpeg():
    """An ffmpeg that is too old is refused in one sentence, before any work starts."""
    path = os.path.join(TMP, "old-ffmpeg")
    with open(path, "w") as f:
        f.write("#!/bin/sh\necho 'ffmpeg version 4.4.2-0ubuntu0.22.04.1 Copyright (c) 2000-2021'\n")
    os.chmod(path, 0o755)
    done = subprocess.run([sys.executable, os.path.join(SCRIPTS, "msplit.py"), "new", "any.mp4"], env=dict(os.environ, FFMPEG=path),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    assert done.returncode == 1 and b"needs ffmpeg 6 or newer, and yours is version 4" in done.stdout, done.stdout


def test_geometry():
    """For every page shape and panel count: panels stay on the page, never touch, and are never slivers."""
    for w, h in ((1440, 984), (1440, 400), (630, 1440), (900, 900), (1080, 840)):
        for count in range(1, 7):
            for number in range(1, 9):
                tiers = panels.pick_tiers(count, w / h, number)
                assert sum(tiers) == count
                shapes = panels.lay_out(w, h, tiers, number, 20, 16)
                assert len(shapes) == count
                for shape in shapes:
                    x0, y0, x1, y1 = panels.bounds(shape)
                    assert x0 >= 19.9 and y0 >= 19.9 and x1 <= w - 19.9 and y1 <= h - 19.9
                    assert panels.area(shape) > w * h / count * 0.3, (w, h, tiers, number)
                if (w, h) == (900, 900) and number < 3:
                    whole = sum(panels.mask([s], w, h).count(b"\xff") for s in shapes)
                    assert whole == panels.mask(shapes, w, h).count(b"\xff"), "panels overlap"


def main():
    tests = {k[5:]: v for k, v in globals().items() if k.startswith("test_")}
    names = sys.argv[1:] or list(tests)
    failed = 0

    def run(name):
        t = time.time()
        try:
            tests[name]()
            return name, None, time.time() - t
        except Exception as e:                                       # noqa: BLE001 - report every failure
            return name, f"{type(e).__name__}: {e}", time.time() - t
    with ThreadPoolExecutor(max_workers=3) as pool:
        for name, error, took in pool.map(run, names):
            print(f"{'ok  ' if not error else 'FAIL'} {name:<12} {took:5.1f} s" + (f"\n     {error}" if error else ""), flush=True)
            failed += bool(error)
    print(f"{len(names) - failed} of {len(names)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
