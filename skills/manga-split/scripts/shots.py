"""Find the cuts in a clip, turn shots into manga pages, and choose the frames worth drawing."""
from operator import mul, sub

import media

SMALL = (64, 36)
LOOK = (320, 180)


def _distance(a, b):
    """Mean absolute difference of two raw frames, 0 to 255."""
    return sum(map(abs, map(sub, a, b))) / len(a)


def read_small(path, chain):
    return list(media.stream_frames(path, chain, SMALL, 3, "yuv444p"))


def find_cuts(frames, fps, sensitivity=1.0):
    """Frame numbers where a new shot starts: {frame: "hard" or "soft"}.

    A hard cut is a jump that stands far above its own neighbourhood, so a fast pan (every frame
    differs a lot) does not trigger it. A flash does jump, but the picture comes back, so it is
    dropped. A dissolve never jumps; it shows up as a slow drift between two still pictures.
    """
    n = len(frames)
    if n < 4:
        return {}
    jump = [0.0] + [_distance(frames[i - 1], frames[i]) for i in range(1, n)]
    reach = max(3, round(fps * 0.4))
    cuts = {}
    for i in range(2, n - 2):
        around = sorted(jump[max(1, i - reach):i] + jump[i + 1:i + 1 + reach])
        usual = around[int(len(around) * 0.8)]
        if jump[i] < 7.0 / sensitivity or jump[i] < (usual * 2.6 + 2.0) / sensitivity:
            continue
        wait = max(3, round(fps * 0.2))
        into = min(_distance(frames[i - 1], f) for f in frames[i + 1:i + 1 + wait])
        back = min(_distance(frames[i], f) for f in frames[max(0, i - 1 - wait):i - 1])
        if min(into, back) < jump[i] * 0.3:
            continue                                                 # into or out of a flash: the old picture returns
        cuts[i] = "hard"

    half, rest = max(3, round(fps * 0.6)), max(2, round(fps * 0.3))
    drift = [0.0] * n
    for i in range(half + rest, n - half - rest):
        a, b = i - half, i + half
        if any(a - rest <= c <= b + rest for c in cuts):
            continue
        still = _distance(frames[a - rest], frames[a]) + _distance(frames[b], frames[b + rest])
        drift[i] = _distance(frames[a], frames[b]) - 1.5 * still
    limit = 14.0 / sensitivity
    i = 0
    while i < n:
        if drift[i] <= limit:
            i += 1
            continue
        j = i
        while j < n and drift[j] > limit:
            j += 1
        middle = (i + j - 1) // 2
        if _is_blend(frames[middle - half], frames[middle], frames[middle + half]):
            cuts[middle] = "soft"
        i = j + half
    return dict(sorted(cuts.items()))


def _is_blend(before, middle, after):
    """Halfway through a dissolve you see both pictures at once; halfway through a fade, neither."""
    change = _distance(before, after)
    both = bytes((p + q) >> 1 for p, q in zip(before, after))
    if _distance(both, middle) < change * 0.3:
        return True
    grey = SMALL[0] * SMALL[1]                                       # the first plane is brightness
    low, high = sorted(sum(f[:grey]) / grey for f in (before, after))
    now = sum(middle[:grey]) / grey
    return now < low * 0.5 or now > 255 - (255 - high) * 0.5


def make_pages(total, cuts, fps, shortest=1.6, longest=5.0):
    """Group shots into pages. Returns [(start, end, why)] in frames, end not included.

    `why` says what starts the page: "start", a "hard" or "soft" cut, or "split" (one long shot
    shared by several pages).
    """
    marks = [(0, "start")] + [(f, kind) for f, kind in sorted(cuts.items()) if 0 < f < total]
    low = shortest * fps
    kept = []
    for f, kind in marks:
        if kept and f - kept[-1][0] < low:
            continue                                                 # too soon: stays on the same page
        kept.append((f, kind))
    if len(kept) > 1 and total - kept[-1][0] < low * 0.75:
        kept.pop()
    pages = []
    for k, (f, kind) in enumerate(kept):
        end = kept[k + 1][0] if k + 1 < len(kept) else total
        parts = max(1, -(-(end - f) // round(longest * fps)))
        edges = [f + round((end - f) * p / parts) for p in range(parts + 1)]
        pages += [(edges[p], edges[p + 1], kind if p == 0 else "split") for p in range(parts)]
    return pages


def candidates(start, end, cuts, count, fps, tries=5):
    """Frame numbers to audition for each of `count` moments of a page, clear of cuts and blur."""
    inner = [c for c in cuts if start < c < end]
    edges = [start, *inner, end]
    if len(edges) - 1 == count:                                      # one shot per panel
        spans = list(zip(edges, edges[1:]))
    else:
        step = (end - start) / count
        spans = [(start + step * k, start + step * (k + 1)) for k in range(count)]
    out = []
    for a, b in spans:
        room = b - a
        pad = min(room * 0.2, fps * 0.25)
        picks = sorted({int(a + pad + (room - 2 * pad) * t / (tries - 1)) for t in range(tries)})
        near = round(fps * 0.08)
        clear = [p for p in picks if all(not (c - near <= p < c + near) for c in inner)]
        out.append(clear or picks)
    return out


def study(buf, size=LOOK):
    """How crisp a grey frame is, where its detail sits, and its middle grey."""
    w, h = size
    flat = list(map(sub, buf[1:], buf))
    down = list(map(sub, buf[w:], buf))
    crisp = (sum(map(mul, flat, flat)) + sum(map(mul, down, down))) / (w * h)
    cols, rows = [0.0] * w, [0.0] * h
    for y in range(0, h - 1, 2):
        line = list(map(abs, down[y * w:(y + 1) * w]))
        rows[y] = rows[y + 1] = float(sum(line))
        cols = list(map(float.__add__, cols, map(float, line)))
    ordered = sorted(buf[::37])
    return {"crisp": crisp, "cols": cols, "rows": rows, "mid": ordered[len(ordered) // 2] / 255}


def best_window(energy, share):
    """Centre (0 to 1) of the window covering `share` of the axis that holds the most detail."""
    n = len(energy)
    size = max(1, min(n, round(n * share)))
    if size >= n:
        return 0.5
    lift = sum(energy) / n * 0.6                                     # the middle wins ties
    score = [e + lift * (1 - abs(2 * i / (n - 1) - 1)) for i, e in enumerate(energy)]
    run = best = sum(score[:size])
    at = 0
    for i in range(1, n - size + 1):
        run += score[i + size - 1] - score[i - 1]
        if run > best:
            best, at = run, i
    return (at + size / 2) / n


def choose_stills(path, chain, wanted):
    """`wanted` is a list of candidate lists. Returns the crispest frame of each, with its study."""
    every = sorted({f for group in wanted for f in group})
    seen = {}
    for start in range(0, len(every), 60):                           # keep the select filter short
        part = every[start:start + 60]
        looks = media.stream_frames(path, f"{chain},{media.pick_filter(part)}", LOOK)
        seen.update({f: study(buf) for f, buf in zip(part, looks)})
    picks = []
    for group in wanted:
        usable = [f for f in group if f in seen] or [min(seen, key=lambda f: abs(f - group[0]))]
        middle = usable[len(usable) // 2]
        best = max(usable, key=lambda f: seen[f]["crisp"] * (1.08 if f == middle else 1))
        picks.append((best, seen[best]))
    return picks
