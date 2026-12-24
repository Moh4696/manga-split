"""Page geometry: a page is a rectangle, and every panel comes from slicing it with slanted lines."""
import math


def rectangle(w, h, margin):
    return [(margin, margin), (w - margin, margin), (w - margin, h - margin), (margin, h - margin)]


def keep_side(poly, point, normal):
    """The part of a convex polygon on the side of a line that `normal` points to."""
    def height(p):
        return (p[0] - point[0]) * normal[0] + (p[1] - point[1]) * normal[1]
    out = []
    for i, a in enumerate(poly):
        b = poly[(i + 1) % len(poly)]
        ha, hb = height(a), height(b)
        if ha >= 0:
            out.append(a)
        if (ha > 0 > hb) or (ha < 0 < hb):
            t = ha / (ha - hb)
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def slice_poly(poly, across, at, tilt, gutter):
    """Cut a polygon in two at fraction `at`, leaving a gutter. `across` cuts into top and bottom."""
    x0, y0, x1, y1 = bounds(poly)
    turn = math.radians(tilt)
    if across:
        point, normal = ((x0 + x1) / 2, y0 + (y1 - y0) * at), (-math.sin(turn), math.cos(turn))
    else:
        point, normal = (x0 + (x1 - x0) * at, (y0 + y1) / 2), (math.cos(turn), math.sin(turn))
    half = gutter / 2
    after = (point[0] + normal[0] * half, point[1] + normal[1] * half)
    before = (point[0] - normal[0] * half, point[1] - normal[1] * half)
    return (keep_side(poly, before, (-normal[0], -normal[1])), keep_side(poly, after, normal))


def inset(poly, by):
    """Shrink a convex polygon by the same distance on every side."""
    cx = sum(p[0] for p in poly) / len(poly)
    cy = sum(p[1] for p in poly) / len(poly)
    out = list(poly)
    for i, a in enumerate(poly):
        b = poly[(i + 1) % len(poly)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        if length < 1e-6:
            continue
        nx, ny = -dy / length, dx / length
        if (cx - a[0]) * nx + (cy - a[1]) * ny < 0:
            nx, ny = -nx, -ny
        out = keep_side(out, (a[0] + nx * by, a[1] + ny * by), (nx, ny))
    return out


def bounds(poly):
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    return min(xs), min(ys), max(xs), max(ys)


def area(poly):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1]))) / 2


def pick_tiers(count, ratio, number):
    """How many panels sit in each row of page `number`, for a page of this width:height ratio."""
    if count == 1:
        return [1]
    rows = 1 if ratio >= 1.75 else 2 if ratio >= 0.95 else 3
    rows = min(rows, count)
    low, extra = divmod(count, rows)
    tiers = [low + (1 if r < extra else 0) for r in range(rows)]
    return tiers if number % 2 else tiers[::-1]                      # big panel at the bottom, then the top


def _shares(count, number, salt):
    """Uneven but repeatable widths, so pages do not all look the same."""
    raw = [1 + 0.34 * math.sin(2.4 * number + 1.9 * k + salt) for k in range(count)]
    return [r / sum(raw) for r in raw]


def _cut_into(poly, shares, across, tilts, gutter):
    pieces, rest, left = [], poly, 1.0
    for share, tilt in zip(shares[:-1], tilts):
        piece, rest = slice_poly(rest, across, share / left, tilt, gutter)
        pieces.append(piece)
        left -= share
    return pieces + [rest]


def lay_out(w, h, tiers, number, margin, gutter, slant=7.0, right_to_left=False):
    """Polygons of every panel of a page, in reading order."""
    lean = slant if number % 2 else -slant
    weights = [1.0 if n > 1 else 1.12 for n in tiers]
    rows = _cut_into(rectangle(w, h, margin), [x / sum(weights) for x in weights], True,
                     [lean * 0.4 * (-1) ** r for r in range(len(tiers))], gutter)
    out = []
    for r, (row, count) in enumerate(zip(rows, tiers)):
        pieces = _cut_into(row, _shares(count, number, r), False,
                           [lean * (1.0 if k % 2 == 0 else 0.7) * (-1) ** r for k in range(count)], gutter)
        out += pieces[::-1] if right_to_left else pieces
    return out


def mask(polys, w, h, dx=0, dy=0):
    """A white-on-black PGM of convex polygons, shifted by (-dx, -dy)."""
    rows = [bytearray(w) for _ in range(h)]
    for poly in polys:
        x0, y0, x1, y1 = bounds(poly)
        for y in range(max(0, math.floor(y0 - dy)), min(h, math.ceil(y1 - dy))):
            level = y + 0.5 + dy
            hits = []
            for i, a in enumerate(poly):
                b = poly[(i + 1) % len(poly)]
                if (a[1] <= level) != (b[1] <= level):
                    hits.append(a[0] + (b[0] - a[0]) * (level - a[1]) / (b[1] - a[1]))
            if len(hits) >= 2:
                a, b = max(0, round(min(hits) - dx)), min(w, round(max(hits) - dx))
                if b > a:
                    rows[y][a:b] = b"\xff" * (b - a)
    return b"P5 %d %d 255\n" % (w, h) + b"".join(rows)
