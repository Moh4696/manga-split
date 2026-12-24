"""The built-in ink engine: turn a video frame into a drawn panel with ffmpeg filters only.

Every length is multiplied by `s`, the number of render pixels per finished pixel, so line weight and
dot size look the same at any page size.
"""
import math

import media

STYLES = {
    # paper: page colour. ink: border colour. border: border width in finished pixels.
    "manga": {"paper": "ffffff", "ink": "0b0b0d", "border": 4.0, "mono": True},
    "storyboard": {"paper": "f6f2e9", "ink": "4b4a4d", "border": 2.0, "mono": True},
    "comic": {"paper": "f5ecd7", "ink": "15110f", "border": 5.0, "mono": False},
    "photo": {"paper": "ffffff", "ink": "0b0b0d", "border": 4.0, "mono": False},      # layout guides
}
TINT = "f2b632"


def window(size, box, focus, zoom=1.0):
    """The part of a frame (x, y, w, h) that fills `box` when centred as near `focus` as it can be."""
    (sw, sh), (bw, bh) = size, box
    k = max(bw / sw, bh / sh) * max(1.0, zoom)
    cw, ch = min(sw, bw / k), min(sh, bh / k)
    x = min(max(focus[0] * sw - cw / 2, 0), sw - cw)
    y = min(max(focus[1] * sh - ch / 2, 0), sh - ch)
    return x, y, cw, ch


def _expose(mid, target):
    """Gamma that brings the middle grey of a frame towards `target`."""
    mid = min(max(mid, 0.04), 0.96)
    return min(max(math.log(target) / math.log(mid), 0.5), 1.7)


def _outlines(s, fine, broad, start, gain):
    """Dark lines wherever a fine blur is darker than a broad one (edges, creases, drawn lines)."""
    return (f"format=gray16le,split[f][b];[f]gblur=sigma={fine * s:.2f}[f1];[b]gblur=sigma={broad * s:.2f}[b1];"
            f"[f1][b1]blend=all_expr='clip(65535-(B-A-{start * 65535:.0f})*{gain},0,65535)',format=gray")


def _burst(box, s, focus):
    """Focus lines: tapering black wedges from the panel edge towards the action."""
    w, h = box
    cx, cy = focus[0] * w, focus[1] * h
    bins = 72
    turn = f"(atan2(Y-{cy:.0f},X-{cx:.0f})+PI)*{bins / (2 * math.pi):.4f}"
    noise = "mod(abs(sin(ld(1)*{a})*{b}),1)"
    return (f"st(0,{turn});st(1,floor(ld(0)));st(2,hypot((X-{cx:.0f})/{w * 0.5:.0f},(Y-{cy:.0f})/{h * 0.5:.0f}));"
            f"st(3,{noise.format(a='12.7', b='9187.3')});st(4,{noise.format(a='4.31', b='5711.9')});"
            f"if(gt(ld(3),0.30)*lt(abs(ld(0)-ld(1)-0.5),0.34*(ld(2)-0.74-0.50*ld(4))),0,255)")


def _manga(box, s, look):
    # printed tone comes in sheets, so greys snap to a light and a dark sheet instead of sliding
    turn = 2 * math.pi / (5.4 * s) * 0.70711
    dots = f"(0.5+0.25*(cos((X+Y)*{turn:.5f})+cos((X-Y)*{turn:.5f})))"
    tone = f"st(0,lum(X,Y)/255);if(gt(ld(0),0.66),255,if(lt(ld(0),0.15),0,if(gt(if(gt(ld(0),0.40),0.74,0.47),{dots}),255,0)))"
    graph = (f"split=3[l][t][r];[l]{_outlines(s, 0.75, 2.4, 0.008, 46)}[lines];"
             f"[t]lut=y='255*pow(val/255,{_expose(look['mid'], 0.56):.3f})',gblur=sigma={0.45 * s:.2f},geq=lum='{tone}'[tone];"
             # thin white lines inside the blacks keep dark shapes readable
             f"[r]format=gray16le,split[f][b];[f]gblur=sigma={0.7 * s:.2f}[f1];[b]gblur=sigma={2.6 * s:.2f}[b1];"
             "[f1][b1]blend=all_expr='clip((A-B-2300)*26,0,65535)*lt(B,17000)',format=gray[rim];"
             "[lines][tone]blend=all_mode=multiply[inked];[inked][rim]blend=all_mode=lighten")
    if look.get("lines"):
        graph += f",split[art][blank];[blank]geq=lum='{_burst(box, s, look['centre'])}'[burst];[art][burst]blend=all_mode=multiply"
    return "format=gray," + graph


def _storyboard(box, s, look):
    hatch = f"(0.5+0.5*sin((X+Y*0.82)*{2 * math.pi / (5.5 * s):.5f}))"
    shade = f"st(0,lum(X,Y)/255);if(gt(ld(0),0.62),255,255-{hatch}*min(1,(0.62-ld(0))*2.3)*150)"
    return (f"format=gray,lut=y='255*pow(val/255,{_expose(look['mid'], 0.62):.3f})',split=3[a][b][c];"
            f"[b]negate,gblur=sigma={5 * s:.2f}[soft];"
            "[a][soft]blend=all_expr='min(255,A*255/max(1,255-B))',lut=y='255*pow(val/255,2.6)'[pencil];"
            f"[c]gblur=sigma={2.4 * s:.2f},geq=lum='{shade}'[shade];"
            "[pencil][shade]blend=all_mode=multiply,noise=c0s=13:c0_seed=11,"
            "format=gbrp,lutrgb=r='75+val*(246-75)/255':g='74+val*(242-74)/255':b='77+val*(233-77)/255'")


def _comic(box, s, look):
    paper, ink, tint = (_rgb(c) for c in (STYLES["comic"]["paper"], STYLES["comic"]["ink"], look.get("tint") or TINT))
    screen = f"(0.5+0.5*sin((X-Y*0.55)*{2 * math.pi / (6.4 * s):.5f}))"
    def plane(i):
        return (f"st(0,r(X,Y)/255);if(lt(ld(0),0.20),{ink[i]},if(gt(ld(0),0.72),{paper[i]},"
                f"if(lt(ld(0),0.44)*lt((ld(0)-0.20)/0.24,{screen}),{ink[i]},{tint[i]})))")
    return (f"split[l][t];[l]format=gray,{_outlines(s, 0.9, 2.8, 0.010, 46)},format=gbrp[lines];"
            f"[t]format=gray,lut=y='255*pow(val/255,{_expose(look['mid'], 0.60):.3f})',gblur=sigma={2.2 * s:.2f},format=gbrp,"
            f"geq=r='{plane(0)}':g='{plane(1)}':b='{plane(2)}'[flat];[flat][lines]blend=all_mode=multiply")


def _rgb(text):
    text = text.lstrip("#")
    if len(text) != 6:
        raise ValueError(f"colours are six hex digits, like f2b632 (got {text!r})")
    return [int(text[i:i + 2], 16) for i in (0, 2, 4)]


def draw(still, out, size, box, s, style, look):
    """Draw one panel. `look`: focus (x, y), mid, and optionally zoom, lines, tint."""
    x, y, w, h = window(size, box, look["focus"], look.get("zoom", 1.0))
    centre = ((look["focus"][0] * size[0] - x) / w, (look["focus"][1] * size[1] - y) / h)
    look = dict(look, centre=[min(max(c, 0.25), 0.75) for c in centre])
    chain = f"crop={w:.0f}:{h:.0f}:{x:.0f}:{y:.0f},scale={box[0]}:{box[1]}:flags=lanczos,setsar=1"
    hand = {"manga": _manga, "storyboard": _storyboard, "comic": _comic}.get(style)
    if hand:
        chain += "," + hand(box, s, look)
    media.ffmpeg("-i", still, "-filter_complex", f"[0:v]{chain},format=rgb24[out]", "-map", "[out]", "-frames:v", "1", out)
