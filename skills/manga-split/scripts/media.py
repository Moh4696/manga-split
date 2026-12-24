"""ffmpeg plumbing: find the tools, describe a clip, stream small raw frames into Python."""
import json
import os
import re
import shutil
import subprocess
from fractions import Fraction


OLDEST = 6              # older versions are known to hang while building the film


class MediaError(RuntimeError):
    pass


def tool(name):
    path = os.environ.get(name.upper()) or shutil.which(name)
    if not path:
        raise MediaError(f"{name} is not on your PATH. Install ffmpeg (it includes ffprobe) and try again.")
    return path


def version():
    """ffmpeg's major version, or None for a build that does not say (nightlies)."""
    text = subprocess.run([tool("ffmpeg"), "-version"], stdout=subprocess.PIPE).stdout.decode("utf8", "replace")
    found = re.match(r"ffmpeg version n?(\d+)\.", text)
    return int(found.group(1)) if found else None


def check_version():
    tool("ffprobe")
    have = version()
    if have and have < OLDEST:
        raise MediaError(f"this needs ffmpeg {OLDEST} or newer, and yours is version {have}. Get a current one from ffmpeg.org.")


def ffmpeg(*args):
    """Run ffmpeg quietly; raise with the end of its log when it fails."""
    cmd = [tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *map(str, args)]
    done = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if done.returncode:
        raise MediaError("ffmpeg failed:\n" + done.stderr.decode("utf8", "replace")[-1800:])
    return done.stdout


def stream_frames(path, chain, size, channels=1, fmt="gray"):
    """Yield raw frames (bytes) of `path` after the filter `chain`, scaled to `size`."""
    w, h = size
    cmd = [tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-nostdin", "-i", path, "-map", "0:v:0",
           "-vf", f"{chain},scale={w}:{h}:flags=area,format={fmt}", "-f", "rawvideo", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    want = w * h * channels
    ended = False
    try:
        while True:
            buf = proc.stdout.read(want)
            if len(buf) < want:
                ended = True
                break
            yield buf
    finally:
        proc.stdout.close()
        err = proc.stderr.read().decode("utf8", "replace")
        proc.stderr.close()
        failed = proc.wait()
    if ended and failed:                                             # a caller that stops early is not an error
        raise MediaError("ffmpeg could not read the clip:\n" + err[-1200:])


def pick_filter(frames):
    """A select filter that keeps exactly these frame numbers.

    They are re-timed to a plain 25 fps: left with gaps, ffmpeg would fill them with duplicates.
    """
    terms = "+".join(f"eq(n\\,{n})" for n in frames)
    return f"select='{terms}',settb=1/25,setpts=N,fps=25"


def describe(path, fps=None):
    """Duration, a constant frame rate to work in, and whether there is sound."""
    if not os.path.isfile(path):
        raise MediaError(f"no such file: {path}")
    out = subprocess.run([tool("ffprobe"), "-v", "error", "-show_streams", "-show_format", "-of", "json", path],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if out.returncode:
        raise MediaError("not a readable video: " + out.stderr.decode("utf8", "replace").strip()[-400:])
    info = json.loads(out.stdout)
    video = [s for s in info["streams"] if s.get("codec_type") == "video"
             and not s.get("disposition", {}).get("attached_pic")]
    if not video:
        raise MediaError("this file has no video track")
    rate = Fraction(fps).limit_denominator(1001) if fps else _rate(video[0])
    return {"fps": f"{rate.numerator}/{rate.denominator}",
            "sound": any(s.get("codec_type") == "audio" for s in info["streams"]),
            "seconds": float(info["format"].get("duration") or video[0].get("duration") or 0)}


def _rate(stream):
    rates = []
    for key in ("avg_frame_rate", "r_frame_rate"):
        num, _, den = stream.get(key, "0/0").partition("/")
        if int(num) and int(den or 1):
            rates.append(Fraction(int(num), int(den or 1)))
    rate = rates[0] if rates else Fraction(30)
    for nice in (Fraction(24000, 1001), Fraction(24), Fraction(25), Fraction(30000, 1001), Fraction(30),
                 Fraction(48), Fraction(50), Fraction(60000, 1001), Fraction(60)):
        if abs(rate - nice) < Fraction(1, 100):
            return nice
    return min(max(rate, Fraction(10)), Fraction(60)).limit_denominator(1001)


def base_chain(fps, trim=None):
    """The filters every pass starts with, so frame N is the same picture in all of them."""
    chain = f"fps={fps},scale='trunc(iw*sar/2)*2':'trunc(ih/2)*2',setsar=1"
    if trim:
        x, y, w, h = trim
        chain += f",crop={w}:{h}:{x}:{y}"
    return chain


def frame_size(path, fps):
    """Real picture size after rotation and pixel-aspect correction, read from a decoded frame."""
    ppm = ffmpeg("-i", path, "-map", "0:v:0", "-vf", base_chain(fps), "-frames:v", "1", "-f", "image2pipe",
                 "-c:v", "ppm", "-")
    head = ppm[:40].split()
    return int(head[1]), int(head[2])


def find_bars(path, fps, size, seconds, dark=26):
    """Black bars baked into the picture, as an (x, y, w, h) keep-box, or None.

    A row or column counts as a bar only if its brightest pixel stays dark in every sampled frame.
    """
    w, h = size
    row_peak, col_peak = [0] * h, [0] * w
    for k in range(9):
        buf = ffmpeg("-ss", f"{seconds * (k + 0.5) / 9:.3f}", "-i", path, "-map", "0:v:0", "-vf",
                     f"{base_chain(fps)},scale={w}:{h},format=gray", "-frames:v", 1, "-f", "rawvideo", "-")
        if len(buf) < w * h:
            continue
        for y in range(h):
            if row_peak[y] <= dark:
                row_peak[y] = max(row_peak[y], max(buf[y * w:(y + 1) * w]))
        for x in range(w):
            if col_peak[x] <= dark:
                col_peak[x] = max(col_peak[x], max(buf[x::w]))
    rows = [y for y in range(h) if row_peak[y] > dark]
    cols = [x for x in range(w) if col_peak[x] > dark]
    if not rows or not cols:
        return None
    top, bottom, left, right = rows[0], h - 1 - rows[-1], cols[0], w - 1 - cols[-1]
    cut = [side if side >= limit * 0.012 else 0 for side, limit in ((left, w), (top, h), (right, w), (bottom, h))]
    if not any(cut):
        return None
    left, top, right, bottom = [c + 2 if c else 0 for c in cut]      # 2 px more: bar edges are blurred
    kw, kh = (w - left - right) // 2 * 2, (h - top - bottom) // 2 * 2
    if kw < w * 0.3 or kh < h * 0.3:
        return None                                                  # a dark clip, not a letterbox
    return left, top, kw, kh
