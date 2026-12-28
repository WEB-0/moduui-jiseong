#!/usr/bin/env python3
"""sfig: 수능 스타일 삽화 렌더러.

JSON 명세 하나를 받아 수능 문제지와 같은 흑백 선화 스타일의 SVG/PNG를 만든다.

    python sfig.py spec.json out.svg          # out.svg + out.png(300dpi)
    python sfig.py spec.json out.png --dpi 600
    python sfig.py spec.json out.svg --strict  # 경고 시 저장하지 않고 종료 코드 3

명세 형식은 references/spec.md 참고. 지원 type:
    graph   좌표평면(함수, 점, 보조선, 영역, 접선 등) / 축 없이 쓰면 도형·물리 장면
    solid   입체도형(사투상, 숨은 모서리 점선, 단면 음영)
    chart   막대·꺾은선·기후·피라미드·원·산점도 등 도표
    map, timeline, ternary, pedigree    지도, 연표, 삼각 그래프, 가계도
    table   테두리 표 - 과탐·사탐 자료형
    panels  여러 그림을 (가), (나)… 캡션과 함께 가로로 배치
"""

from __future__ import annotations

import io
import json
import math
import re
import sys
import tempfile
import warnings
from pathlib import Path

import matplotlib
from PIL import Image

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.transforms as mtransforms  # noqa: E402
import numpy as np
from matplotlib import (
    font_manager,  # noqa: E402
    patheffects,  # noqa: E402
)
from matplotlib.patches import (  # noqa: E402
    Arc,
    Circle,
    FancyArrowPatch,
    Polygon,
    Rectangle,
)

# ---------------------------------------------------------------------------
# 스타일 상수 (2026·2027 기출 측정값 기준, 단위 pt / mm)
# ---------------------------------------------------------------------------
MM = 1 / 25.4
STYLE = {
    "font_pt": 9.0,  # 그림 속 글자 (본문 10pt보다 약간 작게)
    "small_pt": 8.0,  # 눈금 숫자, 출처
    "lw_curve": 0.9,  # 그래프 곡선·도형 변
    "lw_axis": 0.55,  # 좌표축
    "lw_guide": 0.5,  # 점선 보조선
    "lw_thin": 0.5,  # 표 선, 해칭
    "dash": (0, (2.2, 1.6)),  # 보조선 점선 패턴
    "point_r_pt": 1.7,  # 점 반지름
    "gray": "0.72",  # 음영 (단면, 영역)
    "gray_light": "0.88",
    "ink": "black",
}

KOREAN_SERIF = ["NanumMyeongjo", "Noto Serif CJK KR", "Batang", "UnBatang", "AppleMyungjo"]
LATIN_SERIF = ["Times New Roman", "Times", "Nimbus Roman", "Liberation Serif", "TeX Gyre Termes", "DejaVu Serif"]
KOREAN_SANS = ["NanumGothic", "AppleGothic", "Noto Sans CJK KR", "Malgun Gothic", "Noto Sans CJK JP"]


def _pick_font(cands):
    have = {f.name for f in font_manager.fontManager.ttflist}
    for c in cands:
        if c in have:
            return c
    return "DejaVu Serif"


def setup_style(sans: bool = False, english: bool = False):
    fam = _pick_font(KOREAN_SANS if sans else KOREAN_SERIF)
    # AppleMyungjo의 작은 글자가 Agg PNG의 왼쪽 아래에 잘려 나오는 현상을 피한다.
    # 다른 한글 명조가 없는 Mac에서만 고딕을 우선하고, 한글 글꼴이 하나뿐이면 유지한다.
    if fam == "AppleMyungjo":
        fam = _pick_font(["Apple SD Gothic Neo", "AppleGothic", fam])
        english = True  # 숫자와 영문에는 명조 계열을 유지한다.
    fams = [_pick_font(LATIN_SERIF), fam] if english else [fam, "DejaVu Serif"]
    plt.rcParams.update(
        {
            "font.family": fams,
            "font.size": STYLE["font_pt"],
            "mathtext.fontset": "cm",  # 수식은 Computer Modern (평가원 조판과 같은 계열)
            "axes.unicode_minus": True,
            "svg.fonttype": "path",  # 글꼴 없는 환경에서도 똑같이 보이게
            "savefig.transparent": False,
            "hatch.linewidth": STYLE["lw_thin"],
        }
    )


# ---------------------------------------------------------------------------
# 수식 해석, 입력 검증, 화면 좌표 기반의 배치 검사
if __package__:
    from .sfig_layout import _ax_paths, _collides, check_layout
    from .sfig_math import (
        SpecError,
        _compile,
        derivative,
        finite,
        num,
        pt,
        resolve_point,
    )
    from .sfig_validate import require, table_cells, validate
else:
    from sfig_layout import _ax_paths, _collides, check_layout
    from sfig_math import (
        SpecError,
        _compile,
        derivative,
        finite,
        num,
        pt,
        resolve_point,
    )
    from sfig_validate import require, table_cells, validate

_POS = {  # 라벨 위치 → (dx, dy) 단위 벡터, ha, va
    "n": (0, 1, "center", "bottom"),
    "s": (0, -1, "center", "top"),
    "e": (1, 0, "left", "center"),
    "w": (-1, 0, "right", "center"),
    "ne": (0.75, 0.75, "left", "bottom"),
    "nw": (-0.75, 0.75, "right", "bottom"),
    "se": (0.75, -0.75, "left", "top"),
    "sw": (-0.75, -0.75, "right", "top"),
    "c": (0, 0, "center", "center"),
}


_AUTO_ORDER = ["ne", "nw", "se", "sw", "n", "e", "s", "w"]


def put_text(ax, xy, text, pos="ne", off=3.0, size=None, inner=False, **kw):
    if kw.pop("halo", False):
        kw["path_effects"] = [patheffects.withStroke(linewidth=2.2, foreground="white")]
    if pos == "auto_origin":  # 원점 O: sw 우선, 막히면 다른 칸
        ax.__dict__.setdefault("_sfig_auto", []).insert(
            0, (xy, text, off, size, {**kw, "_order": ["sw", "se", "nw", "ne"]})
        )
        return None
    if pos == "auto":  # 그리기가 끝난 뒤 빈 자리를 찾아 배치 (resolve_auto_labels)
        ax.__dict__.setdefault("_sfig_auto", []).append((xy, text, off, size, kw))
        return None
    require(pos in _POS, f"pos {pos!r} 위치 오류. 사용 가능 위치 {', '.join(_POS)}, auto")
    dx, dy, ha, va = _POS[pos]
    if inner:
        kw["gid"] = "inner"
    return ax.annotate(
        text,
        xy=xy,
        xytext=(dx * off, dy * off),
        textcoords="offset points",
        ha=ha,
        va=va,
        fontsize=size or STYLE["font_pt"],
        annotation_clip=False,
        zorder=6,
        **kw,
    )


def ls_of(el):
    return STYLE["dash"] if el.get("style") == "dashed" else "-"


def lw_of(el):
    """점선은 기본적으로 가는 보조선 굵기, 실선은 곡선 굵기"""
    return el.get("lw", STYLE["lw_guide"] if el.get("style") == "dashed" else STYLE["lw_curve"])


def draw_point(ax, xy, fill="filled"):
    r = STYLE["point_r_pt"]
    ax.plot(
        [xy[0]],
        [xy[1]],
        marker="o",
        ms=r * 2,
        mfc="black" if fill == "filled" else "white",
        mec="black",
        mew=0.7,
        zorder=8,
        clip_on=False,
    )


def _suggest(name, options):
    import difflib

    m = difflib.get_close_matches(str(name), [str(o) for o in options], n=3, cutoff=0.5)
    return f" (혹시 {', '.join(m)}?)" if m else f" (가능한 값: {', '.join(sorted(map(str, options)))})"


def arrow(ax, a, b, lw=None, head=4.5, both=False, color="black", zorder=5, gid=None):
    """head: 화살촉 길이(pt). 수능 기출처럼 가늘고 작은 촉."""
    style = "<|-|>" if both else "-|>"
    ax.add_patch(
        FancyArrowPatch(
            a,
            b,
            arrowstyle=f"{style},head_length={head / 10:.2f},head_width={head * 0.3 / 10:.2f}",
            lw=lw or STYLE["lw_axis"],
            color=color,
            shrinkA=0,
            shrinkB=0,
            mutation_scale=10,
            zorder=zorder,
            clip_on=False,
            gid=gid,
        )
    )


# ---------------------------------------------------------------------------
# type: graph
# ---------------------------------------------------------------------------
def render_graph(ax, spec):
    xlim = [num(v) for v in spec.get("xlim", [-5, 5])]
    ylim = [num(v) for v in spec.get("ylim", [-5, 5])]
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    if spec.get("aspect", "equal") == "equal":
        ax.set_aspect("equal", adjustable="box")
    ax.axis("off")
    axes = spec.get("axes", {"x": "x", "y": "y", "origin": "O"})
    xr, yr = xlim[1] - xlim[0], ylim[1] - ylim[0]

    if axes and axes.get("style") == "box":
        _box_axes(ax, axes)
    elif axes:
        ox, oy = [num(v) for v in axes.get("at", [0, 0])]
        ext = 0.03
        arrow(ax, (xlim[0], oy), (xlim[1] + ext * xr, oy))
        if not axes.get("hide_y"):
            arrow(ax, (ox, ylim[0]), (ox, ylim[1] + ext * yr))
        if axes.get("x"):
            put_text(ax, (xlim[1] + ext * xr, oy), axis_label(axes["x"]), axes.get("x_pos", "s"), off=3)
        if axes.get("y") and not axes.get("hide_y"):
            if axes.get("y_stack"):  # 과탐식: 세로로 한 글자씩 쌓은 축 이름 (y축 왼쪽 가운데)
                ax.annotate(
                    stack_label(axes["y"]),
                    xy=(ox, (ylim[0] + ylim[1]) / 2 if "y_stack_at" not in axes else num(axes["y_stack_at"])),
                    xytext=(-axes.get("y_stack_off", 12), 0),
                    textcoords="offset points",
                    ha="right",
                    va="center",
                    linespacing=1.0,
                    fontsize=STYLE["small_pt"],
                    annotation_clip=False,
                    zorder=6,
                )
            else:
                put_text(ax, (ox, ylim[1] + ext * yr), axis_label(axes["y"]), axes.get("y_pos", "w"), off=3)
        if axes.get("origin"):
            o = axes["origin"]
            put_text(ax, (ox, oy), o, axes.get("origin_pos", "auto_origin"), off=axes.get("origin_off", 2.5))

    for i, el in enumerate(spec.get("elements", [])):
        kind = el.get("kind")
        if kind not in GRAPH_KINDS:
            raise SpecError(f"elements[{i}]: 알 수 없는 kind {kind!r}{_suggest(kind, GRAPH_KINDS)}")
        try:
            GRAPH_KINDS[kind](ax, el, xlim, ylim)
        except KeyError as e:
            raise SpecError(
                f"elements[{i}] (kind {kind!r}): 필수 키 {e.args[0]!r}가 없음 → references/spec.md 표 확인"
            ) from None


def axis_label(t):
    """영문 한두 글자(x, y, t, v)는 수식 이탤릭, 한글·단위가 섞인 라벨('시간(s)')은 그대로"""
    t = str(t)
    if "$" in t or not t.isascii() or " " in t or "(" in t:
        return t
    return f"${t}$"


def stack_label(t):
    """'막전위(mV)' → 막/전/위/(mV) 세로 쌓기. 괄호 단위는 한 줄로 유지"""
    t = str(t)
    unit = ""
    if "(" in t and t.endswith(")"):
        k = t.index("(")
        t, unit = t[:k], t[k:]
    lines = [c for c in t if c != " "]
    if unit:
        lines.append(unit)
    return "\n".join(lines)


def _box_axes(ax, axes):
    """테두리 상자형 그래프(지구과학 수온-염분도 등): 눈금 안쪽, 숫자 눈금"""
    ax.axis("on")
    for sp in ax.spines.values():
        sp.set_linewidth(STYLE["lw_axis"])
    ax.tick_params(
        direction="in",
        width=STYLE["lw_axis"],
        length=2.5,
        labelsize=STYLE["small_pt"],
        top=axes.get("ticks_all", False),
        right=axes.get("ticks_all", False),
    )
    if "xticks" in axes:
        ax.set_xticks([num(v) for v in axes["xticks"]], axes.get("xtick_labels"))
    if "yticks" in axes:
        ax.set_yticks([num(v) for v in axes["yticks"]], axes.get("ytick_labels"))
    if axes.get("xlabel"):
        ax.set_xlabel(axes["xlabel"], fontsize=STYLE["small_pt"], labelpad=2)
    if axes.get("ylabel"):
        if axes.get("y_stack", True):
            ax.set_ylabel(
                stack_label(axes["ylabel"]),
                rotation=0,
                ha="right",
                va="center",
                fontsize=STYLE["small_pt"],
                linespacing=1.0,
                labelpad=4,
            )
        else:
            ax.set_ylabel(axes["ylabel"], fontsize=STYLE["small_pt"])
    if axes.get("invert_y"):
        ax.invert_yaxis()


def _samples(dom, n=1200):
    return np.linspace(num(dom[0]), num(dom[1]), n)


def k_function(ax, el, xlim, ylim):
    f = _compile(el["expr"], ("x",))
    dom = el.get("domain", xlim)
    x = _samples(dom)
    for c in f.cuts:
        if not x[0] < c < x[-1]:
            continue
        left, right = math.nextafter(c, -math.inf), math.nextafter(c, math.inf)
        a, b, t = map(float, (f(x=left), f(x=right), f(x=c)))
        if all(np.isfinite([a, b, t])):
            sides = []
            for value in [a, b]:
                if not math.isclose(value, t, abs_tol=1e-10) and all(
                    not math.isclose(value, old, abs_tol=1e-10) for old in sides
                ):
                    sides.append(value)
            if not sides:
                continue
            for y in sides:
                if xlim[0] <= c <= xlim[1] and ylim[0] <= y <= ylim[1]:
                    draw_point(ax, (c, y), "open")
            if xlim[0] <= c <= xlim[1] and ylim[0] <= t <= ylim[1]:
                draw_point(ax, (c, t))
        x = np.concatenate([x[(x < c) | np.isnan(x)], [left, np.nan, right], x[x > c]])
    y = np.asarray(f(x=x), dtype=float) * np.ones_like(x)
    y[~np.isfinite(x)] = np.nan
    require(np.isfinite(y).any(), "수식 결과가 전체 구간에서 유한하지 않습니다.")
    # 화면 밖으로 크게 벗어나는 구간은 자르고(수직점근선 처리), 나머지는 축 영역으로 클립
    pad = (ylim[1] - ylim[0]) * 0.6
    y[(y < ylim[0] - pad) | (y > ylim[1] + pad)] = np.nan
    jumps = np.abs(np.diff(y)) > (ylim[1] - ylim[0]) * 0.5
    y[1:][jumps] = np.nan
    ax.plot(x, y, color="black", lw=lw_of(el), ls=ls_of(el), zorder=4, solid_capstyle="butt")
    _curve_label(ax, el, f)
    _end_points(ax, el, f)


def _curve_label(ax, el, f=None, at_xy=None):
    if not el.get("label"):
        return
    if "label_at" not in el and f is not None:
        x = _samples(el.get("domain", ax.get_xlim()))
        y = f(x=x) * np.ones_like(x)
        lo, hi = ax.get_ylim()
        left, right = ax.get_xlim()
        visible = x[(left <= x) & (x <= right) & (lo <= y) & (y <= hi)]
        require(visible.size, "라벨을 붙일 수 있는 곡선이 표시 범위에 없습니다.")
        el = {**el, "label_at": visible[int(0.8 * len(visible))], "label_pos": el.get("label_pos", "auto")}
    if "label_at" in el:
        la = el["label_at"]
        if isinstance(la, list):
            xy = pt(la)
        else:
            lx = num(la)
            xy = (lx, float(f(x=np.array(lx)))) if f else (lx, 0)
            yl = ax.get_ylim()
            if f and not (yl[0] <= xy[1] <= yl[1]):
                # 곡선이 화면 밖이면, label_at 쪽에서 가장 가까운 '화면 안' 곡선 끝점에 붙인다
                dom = el.get("domain", ax.get_xlim())
                xs = _samples(dom, 2000)
                ys = f(x=xs) * np.ones_like(xs)
                inside = (ys >= yl[0]) & (ys <= yl[1])
                if inside.any():
                    k = np.argmin(np.where(inside, np.abs(xs - lx), np.inf))
                    xy = (xs[k], ys[k])
    else:
        xy = at_xy
    put_text(ax, xy, el["label"], el.get("label_pos", "ne"), off=el.get("label_off", 3))


def _end_points(ax, el, f):
    for key in ("open_ends", "closed_ends"):
        for xv in el.get(key, []):
            xv = num(xv)
            draw_point(ax, (xv, float(f(x=np.array(xv)))), "open" if key == "open_ends" else "filled")


def k_param(ax, el, xlim, ylim):
    fx, fy = _compile(el["x"], ("t",)), _compile(el["y"], ("t",))
    t = _samples(el.get("t", [0, 2 * math.pi]))
    x, y = fx(t=t) * np.ones_like(t), fy(t=t) * np.ones_like(t)
    require((np.isfinite(x) & np.isfinite(y)).any(), "매개변수 수식이 구간 전체에서 정의되지 않습니다.")
    ax.plot(x, y, color="black", lw=lw_of(el), ls=ls_of(el), zorder=4)
    _curve_label(ax, el)


def k_implicit(ax, el, xlim, ylim):
    """F(x,y)=0 곡선 (원, 타원, 쌍곡선, 포물선 x=ay^2 등)"""
    F = _compile(el["expr"], ("x", "y"))
    gx = np.linspace(xlim[0], xlim[1], 900)
    gy = np.linspace(ylim[0], ylim[1], 900)
    X, Y = np.meshgrid(gx, gy)
    z = F(x=X, y=Y) * np.ones_like(X)
    require(
        np.isfinite(z).any() and np.nanmin(z) <= 0 <= np.nanmax(z) and np.nanmin(z) != np.nanmax(z),
        "표시 범위에서 음함수 곡선을 확인할 수 없습니다.",
    )
    contour = ax.contour(
        X,
        Y,
        z,
        levels=[0],
        colors="black",
        linewidths=el.get("lw", STYLE["lw_curve"]),
        linestyles="dashed" if el.get("style") == "dashed" else "solid",
        zorder=4,
    )
    require(any(len(path) > 1 for path in contour.get_paths()), "음함수 곡선이 없습니다.")
    _curve_label(ax, el)


def k_line(ax, el, xlim, ylim):
    """무한 직선: through=[p1,p2] 또는 point+slope. 화면 끝까지 그린다 (clip 범위는 extent로 조절)."""
    if "through" in el:
        (x1, y1), (x2, y2) = pt(el["through"][0]), pt(el["through"][1])
    else:
        x1, y1 = pt(el["point"])
        s = num(el["slope"])
        x2, y2 = x1 + 1, y1 + s
    ext = el.get("xrange", xlim)
    if abs(x2 - x1) < 1e-12:
        xs, ys = [x1, x1], ylim
    else:
        s = (y2 - y1) / (x2 - x1)
        xs = [num(ext[0]), num(ext[1])]
        ys = [y1 + s * (xx - x1) for xx in xs]
    ax.plot(xs, ys, color="black", lw=lw_of(el), ls=ls_of(el), zorder=4)
    if el.get("label"):
        put_text(ax, pt(el["label_at"]), el["label"], el.get("label_pos", "ne"))


def k_segment(ax, el, xlim, ylim):
    a, b = pt(el["from"]), pt(el["to"])
    ax.plot(
        [a[0], b[0]],
        [a[1], b[1]],
        color="black",
        lw=el.get("lw", STYLE["lw_guide"] if el.get("style") == "dashed" else STYLE["lw_curve"]),
        ls=ls_of(el),
        zorder=4,
        clip_on=False,
        solid_capstyle="butt",
    )
    if el.get("label"):
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        put_text(ax, mid, el["label"], el.get("label_pos", "n"))


def k_polyline(ax, el, xlim, ylim):
    p = np.array([pt(q) for q in el["points"]])
    ax.plot(p[:, 0], p[:, 1], color="black", lw=lw_of(el), ls=ls_of(el), zorder=4, clip_on=False)


def k_tangent(ax, el, xlim, ylim):
    """곡선 y=expr 위 x=a 에서의 접선 (수치미분). xrange로 그릴 범위 지정"""
    f = _compile(el["expr"], ("x",))
    a = num(el["x"])
    fa = finite(f(x=a), "접선")
    s = derivative(f, a)
    xs = [num(v) for v in el.get("xrange", xlim)]
    ax.plot(
        xs,
        [fa + s * (xx - a) for xx in xs],
        color="black",
        lw=el.get("lw", STYLE["lw_curve"]),
        ls=ls_of(el),
        zorder=4,
    )
    if el.get("label"):
        put_text(ax, pt(el["label_at"]), el["label"], el.get("label_pos", "ne"))


def k_asymptote(ax, el, xlim, ylim):
    """점근선(점선): x=값 또는 y=값"""
    kw = dict(color="black", lw=STYLE["lw_guide"], ls=STYLE["dash"], zorder=3)
    if "x" in el:
        v = num(el["x"])
        ax.plot([v, v], ylim, **kw)
        if el.get("label"):
            put_text(ax, (v, ylim[1]), el["label"], el.get("label_pos", "e"))
    else:
        v = num(el["y"])
        xr = [num(q) for q in el.get("xrange", xlim)]
        ax.plot(xr, [v, v], **kw)
        if el.get("label"):
            put_text(ax, (xlim[1], v), el["label"], el.get("label_pos", "n"))


def k_point(ax, el, xlim, ylim):
    xy = resolve_point(el)
    if not (xlim[0] <= xy[0] <= xlim[1] and ylim[0] <= xy[1] <= ylim[1]):
        ax.__dict__.setdefault("_sfig_warns", []).append(f"점 {xy}이 표시 범위 밖입니다.")
        return
    if el.get("fill", "filled") != "none":
        draw_point(ax, xy, el.get("fill", "filled"))
    if el.get("label"):
        put_text(ax, xy, el["label"], el.get("pos", "ne"), off=el.get("off", 3.5), halo=el.get("bg", False))


def k_guides(ax, el, xlim, ylim):
    """점에서 x축·y축으로 내리는 점선 보조선 + 축 위 눈금 라벨 (at | on+x | intersect)"""
    x, y = resolve_point(el)
    ox, oy = [num(v) for v in el.get("axes_at", [0, 0])]
    kw = dict(color="black", lw=STYLE["lw_guide"], ls=STYLE["dash"], zorder=3)
    if el.get("to_x", True):
        ax.plot([x, x], [oy, y], **kw)
    if el.get("to_y", True):
        ax.plot([ox, x], [y, y], **kw)
    if el.get("xlabel") is not None:
        put_text(
            ax, (x, oy), el["xlabel"], el.get("xlabel_pos", "s" if y >= oy else "n"), off=el.get("xlabel_off", 2.5)
        )
    if el.get("ylabel") is not None:
        put_text(
            ax, (ox, y), el["ylabel"], el.get("ylabel_pos", "w" if x >= ox else "e"), off=el.get("ylabel_off", 3.5)
        )


def k_tick(ax, el, xlim, ylim):
    """축 위 라벨만 (보조선 없이). axis='x'|'y'"""
    v = num(el["at"])
    ox, oy = [num(q) for q in el.get("axes_at", [0, 0])]
    if el["axis"] == "x":
        put_text(ax, (v, oy), el["label"], el.get("pos", "s"), off=el.get("off", 2.5))
        if el.get("mark", False):
            ax.plot([v, v], [oy, oy + (ylim[1] - ylim[0]) * 0.012], color="black", lw=STYLE["lw_axis"])
    else:
        put_text(ax, (ox, v), el["label"], el.get("pos", "w"), off=el.get("off", 3.5))
        if el.get("mark", False):
            ax.plot([ox, ox + (xlim[1] - xlim[0]) * 0.012], [v, v], color="black", lw=STYLE["lw_axis"])


def k_region(ax, el, xlim, ylim):
    """두 곡선 사이 음영: upper, lower 식, domain"""
    fu = _compile(el["upper"], ("x",))
    fl = _compile(el.get("lower", "0"), ("x",))
    x = _samples(el["domain"], 600)
    yu = fu(x=x) * np.ones_like(x)
    yl = fl(x=x) * np.ones_like(x)
    require(np.isfinite(yu).all() and np.isfinite(yl).all(), "영역에 유한하지 않은 함수값이 있습니다.")
    if el.get("hatch"):
        ax.fill_between(x, yl, yu, facecolor="white", edgecolor="black", hatch=el["hatch"], lw=0, zorder=2)
    else:
        ax.fill_between(x, yl, yu, color=el.get("color", STYLE["gray_light"]), lw=0, zorder=2)


def k_polygon(ax, el, xlim, ylim):
    p = [pt(q) for q in el["points"]]
    fill = el.get("fill")
    ax.add_patch(
        Polygon(
            p,
            closed=el.get("closed", True),
            facecolor=(STYLE["gray"] if fill == "gray" else STYLE["gray_light"] if fill == "light" else "none"),
            edgecolor="black",
            lw=lw_of(el),
            ls=ls_of(el),
            hatch=el.get("hatch"),
            zorder=3 if fill else 4,
            joinstyle="miter",
        )
    )
    for q, lab, pos in zip(p, el.get("labels", []), el.get("label_pos", ["auto"] * len(p))):
        if not lab:
            continue
        if pos == "auto":  # 무게중심에서 바깥쪽으로
            cx, cy = np.mean([a[0] for a in p]), np.mean([a[1] for a in p])
            ang = math.atan2(q[1] - cy, q[0] - cx)
            pos = ["e", "ne", "n", "nw", "w", "sw", "s", "se"][int(round(ang / (math.pi / 4))) % 8]
        put_text(ax, q, lab, pos, off=2.5)


def k_circle(ax, el, xlim, ylim):
    c = pt(el["center"])
    fill = el.get("fill")
    ax.add_patch(
        Circle(
            c,
            num(el["r"]),
            facecolor=STYLE["gray_light"] if fill else "none",
            edgecolor="black",
            lw=lw_of(el),
            ls=ls_of(el),
            zorder=3,
        )
    )


def k_arc(ax, el, xlim, ylim):
    c = pt(el["center"])
    r = num(el["r"])
    ax.add_patch(
        Arc(
            c,
            2 * r,
            2 * r,
            theta1=num(el["from_deg"]),
            theta2=num(el["to_deg"]),
            color="black",
            lw=lw_of(el),
            ls=ls_of(el),
            zorder=4,
        )
    )


def k_angle(ax, el, xlim, ylim):
    """각 표시: vertex, from, to(두 점). right=true면 직각 기호."""
    v, a, b = pt(el["vertex"]), pt(el["from"]), pt(el["to"])
    ta = math.atan2(a[1] - v[1], a[0] - v[0])
    tb = math.atan2(b[1] - v[1], b[0] - v[0])
    r = num(el.get("r", 0.04 * (xlim[1] - xlim[0])))
    if el.get("right"):
        ua = np.array([math.cos(ta), math.sin(ta)]) * r * 0.8
        ub = np.array([math.cos(tb), math.sin(tb)]) * r * 0.8
        q = np.array(v)
        ax.plot(*zip(q + ua, q + ua + ub, q + ub), color="black", lw=STYLE["lw_guide"], zorder=5)
        return
    d1, d2 = math.degrees(ta), math.degrees(tb)
    if (d2 - d1) % 360 > 180:
        d1, d2 = d2, d1
    ax.add_patch(Arc(v, 2 * r, 2 * r, theta1=d1, theta2=d2, color="black", lw=STYLE["lw_guide"], zorder=5))
    if el.get("label"):
        mid = math.radians(d1 + ((d2 - d1) % 360) / 2)
        lr = r * el.get("label_r", 1.6)
        put_text(ax, (v[0] + lr * math.cos(mid), v[1] + lr * math.sin(mid)), el["label"], "c", off=0)


def k_text(ax, el, xlim, ylim):
    """자유 글자. bg=true면 흰 바탕(무늬 위 글자), inner=true면 겹침 검사 제외(도형 안 글자)"""
    kw = {}
    if el.get("bg"):
        kw["bbox"] = dict(boxstyle="square,pad=0.12", facecolor="white", edgecolor="none")
    put_text(
        ax,
        pt(el["at"]),
        el["text"],
        el.get("pos", "c"),
        off=el.get("off", 0),
        size=el.get("size"),
        inner=el.get("inner", False),
        **kw,
    )


def k_arrow(ax, el, xlim, ylim):
    a, b = pt(el["from"]), pt(el["to"])
    arrow(ax, a, b, lw=el.get("lw", STYLE["lw_curve"]), both=el.get("both", False), gid="chk")
    if el.get("label"):
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        put_text(ax, mid, el["label"], el.get("label_pos", "n"))


def k_dim(ax, el, xlim, ylim):
    """치수선: 양쪽 화살표 + 가운데 라벨 (예: 시간 구간 2t0, 거리 L)"""
    a, b = pt(el["from"]), pt(el["to"])
    arrow(ax, a, b, lw=STYLE["lw_guide"], both=True, head=el.get("head", 3.2), gid="chk")
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    vertical = abs(b[1] - a[1]) > abs(b[0] - a[0])
    put_text(ax, mid, el["label"], el.get("label_pos", "e" if vertical else "n"), off=1.5 if not vertical else 2.5)
    for t in el.get("ticks", []):  # 치수선 끝 세로 보조선
        p0, p1 = pt(t[0]), pt(t[1])
        ax.plot([p0[0], p1[0]], [p0[1], p1[1]], color="black", lw=STYLE["lw_guide"], ls=STYLE["dash"], zorder=3)


def k_rect(ax, el, xlim, ylim):
    """물체(상자). at=왼쪽 아래, w, h, label=가운데 글자, fill=gray|light|none"""
    x, y = pt(el["at"])
    w, h = num(el["w"]), num(el["h"])
    fill = el.get("fill")
    ax.add_patch(
        Rectangle(
            (x, y),
            w,
            h,
            facecolor=STYLE["gray"] if fill == "gray" else STYLE["gray_light"] if fill == "light" else "white",
            edgecolor="black" if fill != "gray" or el.get("edge", True) else "none",
            lw=el.get("lw", STYLE["lw_curve"]),
            hatch=el.get("hatch"),
            zorder=5,
        )
    )
    if el.get("label"):
        put_text(ax, (x + w / 2, y + h / 2), el["label"], "c", off=0, inner=True)


def k_ground(ax, el, xlim, ylim):
    """수평면/벽: 선 + (옵션) 빗금"""
    a, b = pt(el["from"]), pt(el["to"])
    ax.plot([a[0], b[0]], [a[1], b[1]], color="black", lw=STYLE["lw_curve"], zorder=4)
    if el.get("hatch", False):
        n = int(el.get("n", 18))
        L = math.dist(a, b)
        d = (L / n) * 0.8
        ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
        nx, ny = uy, -ux
        for i in range(n + 1):
            px, py = a[0] + ux * L * i / n, a[1] + uy * L * i / n
            ax.plot(
                [px, px + (nx - ux) * d], [py, py + (ny - uy) * d], color="black", lw=STYLE["lw_thin"], zorder=4
            )
    if el.get("label"):
        put_text(ax, pt(el.get("label_at", a)), el["label"], el.get("label_pos", "s"), size=STYLE["small_pt"])


def k_wave(ax, el, xlim, ylim):
    """사인 파형: amplitude, wavelength, phase(rad), x0..x1, y0 기준선"""
    A, lam = num(el["amplitude"]), num(el["wavelength"])
    ph = num(el.get("phase", 0))
    y0 = num(el.get("y0", 0))
    x = _samples(el.get("domain", xlim))
    ax.plot(
        x, y0 + A * np.sin(2 * np.pi * x / lam + ph), color="black", lw=STYLE["lw_curve"], ls=ls_of(el), zorder=4
    )
    _curve_label(ax, el)


GRAPH_KINDS = {
    "function": k_function,
    "param": k_param,
    "implicit": k_implicit,
    "line": k_line,
    "segment": k_segment,
    "polyline": k_polyline,
    "point": k_point,
    "guides": k_guides,
    "tick": k_tick,
    "region": k_region,
    "polygon": k_polygon,
    "circle": k_circle,
    "arc": k_arc,
    "angle": k_angle,
    "text": k_text,
    "arrow": k_arrow,
    "dim": k_dim,
    "rect": k_rect,
    "ground": k_ground,
    "wave": k_wave,
    "tangent": k_tangent,
    "asymptote": k_asymptote,
}


# ---------------------------------------------------------------------------
# type: solid (입체도형)
# ---------------------------------------------------------------------------
def project(p, view):
    """사투상(oblique): 깊이 y축을 화면 대각선으로. view={'angle':35,'depth':0.5}
    또는 view={'azim':-60,'elev':20} 이면 정사영(회전)."""
    x, y, z = p
    if "azim" in view:
        az, el = math.radians(view["azim"]), math.radians(view["elev"])
        xr = x * math.cos(az) - y * math.sin(az)
        yr = x * math.sin(az) + y * math.cos(az)
        return (xr, z * math.cos(el) - yr * math.sin(el))
    a = math.radians(view.get("angle", 35))
    k = view.get("depth", 0.5)
    return (x + k * y * math.cos(a), z + k * y * math.sin(a))


def render_solid(ax, spec):
    ax.axis("off")
    ax.set_aspect("equal")
    view = spec.get("view", {"angle": 35, "depth": 0.5})
    V = {k: [num(c) for c in v] for k, v in spec["vertices"].items()}
    P = {k: project(v, view) for k, v in V.items()}

    def resolve(name):
        return P[name] if isinstance(name, str) else project([num(c) for c in name], view)

    for face in spec.get("faces", []):  # 단면 등 음영 면
        ax.add_patch(
            Polygon(
                [resolve(n) for n in face["points"]],
                closed=True,
                facecolor=STYLE["gray"] if face.get("fill", "gray") == "gray" else STYLE["gray_light"],
                edgecolor="black" if face.get("edge") else "none",
                lw=STYLE["lw_curve"],
                zorder=2,
                alpha=face.get("alpha", 1),
            )
        )
    for e in spec.get("edges", []):
        hidden = False
        if isinstance(e, dict):
            names, hidden = e["path"], e.get("hidden", False)
        else:
            names = e
        pts = [resolve(n) for n in names]
        xs, ys = zip(*pts)
        ax.plot(
            xs,
            ys,
            color="black",
            lw=STYLE["lw_guide"] if hidden else STYLE["lw_curve"],
            ls=STYLE["dash"] if hidden else "-",
            zorder=3 if hidden else 4,
            solid_joinstyle="miter",
        )
    for el in spec.get("ellipses", []):  # 원기둥·원뿔 밑면 등: center, r, 'plane':'xy'
        c = [num(q) for q in el["center"]]
        r = num(el["r"])
        t = np.linspace(0, 2 * np.pi, 361)
        pts = np.array([project((c[0] + r * math.cos(s), c[1] + r * math.sin(s), c[2]), view) for s in t])
        # 앞쪽 반(y<0)은 실선, 뒤쪽 반은 점선(hidden_back=true일 때)
        front = np.sin(t) <= 0
        if el.get("hidden_back", False):
            ax.plot(
                np.where(front, pts[:, 0], np.nan),
                np.where(front, pts[:, 1], np.nan),
                color="black",
                lw=STYLE["lw_curve"],
                zorder=4,
            )
            ax.plot(
                np.where(~front, pts[:, 0], np.nan),
                np.where(~front, pts[:, 1], np.nan),
                color="black",
                lw=STYLE["lw_guide"],
                ls=STYLE["dash"],
                zorder=3,
            )
        else:
            ax.plot(pts[:, 0], pts[:, 1], color="black", lw=STYLE["lw_curve"], zorder=4)
        if el.get("fill"):
            ax.fill(pts[:, 0], pts[:, 1], color=STYLE["gray_light"], zorder=1)
    for sp in spec.get("spheres", []):  # 구: 윤곽 원 + (옵션) 적도 타원(뒤쪽 점선)
        c = project([num(q) for q in sp["center"]], view)
        r = num(sp["r"])
        ax.add_patch(Circle(c, r, facecolor="none", edgecolor="black", lw=STYLE["lw_curve"], zorder=4))
        if sp.get("equator", True):
            t = np.linspace(0, 2 * np.pi, 361)
            ry = r * sp.get("tilt", 0.3)
            ex, ey = c[0] + r * np.cos(t), c[1] + ry * np.sin(t)
            front = np.sin(t) <= 0
            ax.plot(
                np.where(front, ex, np.nan),
                np.where(front, ey, np.nan),
                color="black",
                lw=STYLE["lw_curve"],
                zorder=4,
            )
            ax.plot(
                np.where(~front, ex, np.nan),
                np.where(~front, ey, np.nan),
                color="black",
                lw=STYLE["lw_guide"],
                ls=STYLE["dash"],
                zorder=3,
            )
    for name, lab in spec.get("labels", {}).items():
        if isinstance(lab, dict):
            put_text(ax, P[name], lab["text"], lab.get("pos", "ne"), off=lab.get("off", 2.5))
        else:
            put_text(ax, P[name], lab, _auto_pos(P, name), off=2.5)
    for p in spec.get("points", []):
        draw_point(ax, resolve(p), "filled")
    for ra in spec.get("right_angles", []):
        v, a, b = (np.array(resolve(n)) for n in ra)
        s = spec.get("right_size", 0.25)
        ua = (a - v) / np.linalg.norm(a - v) * s
        ub = (b - v) / np.linalg.norm(b - v) * s
        ax.plot(*zip(v + ua, v + ua + ub, v + ub), color="black", lw=STYLE["lw_guide"], zorder=5)
    ax.autoscale_view()
    ax.margins(0.08)


def _auto_pos(P, name):
    cx = np.mean([p[0] for p in P.values()])
    cy = np.mean([p[1] for p in P.values()])
    q = P[name]
    ang = math.atan2(q[1] - cy, q[0] - cx)
    return ["e", "ne", "n", "nw", "w", "sw", "s", "se"][int(round(ang / (math.pi / 4))) % 8]


# ---------------------------------------------------------------------------
# type: chart (막대/꺾은선)
# ---------------------------------------------------------------------------
HATCHES = [None, "////", "....", "xxxx", "\\\\\\\\", "----"]
FILLS = ["white", "0.35", "0.75", "white", "white", "white"]


def render_chart(ax, spec):
    if spec.get("kind") in CHART_KINDS:
        CHART_KINDS[spec["kind"]](ax, spec)
        if spec.get("source") and spec["kind"] in ("climate", "pie"):
            ax.annotate(
                spec["source"],
                (1, 0),
                xycoords="axes fraction",
                xytext=(0, -spec.get("source_off", 19)),
                textcoords="offset points",
                ha="right",
                va="top",
                fontsize=STYLE["small_pt"] - 1,
            )
        return
    if spec.get("kind", "bar") not in ("bar", "line"):
        raise SpecError(
            f"chart: 알 수 없는 kind {spec['kind']!r}{_suggest(spec['kind'], list(CHART_KINDS) + ['bar', 'line'])}"
        )
    cats, series = spec["categories"], spec["series"]
    kind = spec.get("kind", "bar")
    x = np.arange(len(cats))
    _chart_axes(ax, spec)
    handles = []
    horizontal = kind == "bar" and spec.get("horizontal", False)
    total_width = num(spec.get("bar_width", 0.8))
    w = total_width / len(series)
    for i, sr in enumerate(series):
        name = sr.get("name")
        values = sr["values"]
        if kind == "bar":
            positions = x - total_width / 2 + (i + 0.5) * w
            fc, hatch = _series_style(i, sr)
            bar = ax.barh if horizontal else ax.bar
            artist = bar(
                positions,
                values,
                w,
                facecolor=fc,
                hatch=hatch,
                edgecolor="black",
                lw=STYLE["lw_thin"],
                label=name,
                zorder=3,
            )
        else:
            positions = x
            (artist,) = ax.plot(
                x,
                values,
                color="black",
                lw=STYLE["lw_curve"],
                marker=sr.get("marker", "os^Dv"[i % 5]),
                ms=3.5,
                mfc=fill_color(sr.get("fill", "black" if i % 2 == 0 else "white")),
                ls="--" if sr.get("style", "solid" if i < 2 else "dashed") == "dashed" else "-",
                label=name,
                zorder=3,
            )
        if name:
            handles.append(artist)
        if spec.get("value_labels", kind == "bar"):
            for pos, v in zip(positions, values):
                xy = (v, pos) if horizontal else (pos, v)
                direction = ("e" if v >= 0 else "w") if horizontal else ("n" if v >= 0 else "s")
                put_text(ax, xy, f"{v:g}", direction, off=2 if kind == "bar" else 3.5, size=STYLE["small_pt"] - 1)
    (ax.set_yticks if horizontal else ax.set_xticks)(x, cats)
    _chart_finish(ax, spec, handles if spec.get("legend", len(series) > 1) else None)


def _text_units(t):
    text = re.sub(r"\\(?:mathrm|text|mathit|mathbf)", "", str(t))
    text = re.sub(r"\\[a-zA-Z]+", "M", text)
    return sum(1.0 if ord(c) > 0x2E80 else 0.55 for c in text if c not in "${}^_")


def _table_grid(spec):
    return table_cells(spec)[:2]


def _auto_widths(spec):
    _, nc, cells = table_cells(spec)
    widths = [1.0] * nc
    for i, j, rs, cs, cell in sorted(cells, key=lambda c: c[3]):
        need = max(map(_text_units, str(cell.get("text", "")).split("\n"))) + 1.2
        extra = max(0, need - sum(widths[j : j + cs])) / cs
        for k in range(j, j + cs):
            widths[k] += extra
    return widths


def render_table(ax, spec):
    ax.axis("off")
    rows, nc, cells = table_cells(spec)
    nr = len(rows)
    widths = spec.get("col_widths") or _auto_widths(spec)
    xs = np.concatenate([[0], np.cumsum(widths)])
    W = xs[-1]
    rh = 1.0
    H = nr * rh
    ax.set_xlim(-0.02 * W, W * 1.02)
    ax.set_ylim(-0.02 * H, H * 1.02)
    hdr = 1 if spec.get("header") else 0
    hdr = spec.get("header_rows", hdr)
    lw = STYLE["lw_thin"]
    for i, j, rs, cs, c in cells:
        x0, x1 = xs[j], xs[min(j + cs, nc)]
        y1 = H - i * rh
        y0 = H - (i + rs) * rh
        fill = c.get("fill")
        if fill is None and i < hdr and spec.get("header_fill", True):
            fill = "light"
        if fill is None and spec.get("first_col_fill") and j == 0 and i >= hdr:
            fill = "light"
        ax.add_patch(
            Rectangle(
                (x0, y0),
                x1 - x0,
                y1 - y0,
                facecolor={"light": STYLE["gray_light"], "gray": STYLE["gray"]}.get(fill, "white"),
                edgecolor="black",
                lw=lw,
                zorder=1,
            )
        )
        ax.text(
            (x0 + x1) / 2,
            (y0 + y1) / 2,
            str(c.get("text", "")),
            ha="center",
            va="center",
            fontsize=spec.get("font_pt", STYLE["font_pt"]),
            zorder=3,
            linespacing=1.15,
        )
    if spec.get("bold_border"):
        ax.add_patch(Rectangle((0, 0), W, H, facecolor="none", edgecolor="black", lw=lw * 2, zorder=2))
    if spec.get("note"):
        ax.text(W, -0.15, spec["note"], ha="right", va="top", fontsize=STYLE["small_pt"] - 1)


# ---------------------------------------------------------------------------
# 검수: 라벨끼리 겹침, 라벨이 선을 가로지름
# ---------------------------------------------------------------------------


def resolve_auto_labels(fig):
    """pos='auto' 라벨: 8방향 후보 중 선·도형·다른 라벨과 겹치지 않는 첫 자리"""
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    for ax in fig.axes:
        todo = ax.__dict__.pop("_sfig_auto", [])
        if not todo:
            continue
        paths = _ax_paths(ax)
        for xy, text, off, size, kw in todo:
            kw = dict(kw)
            order = kw.pop("_order", _AUTO_ORDER)
            placed = None
            for o in (off, off + 2.5, off + 5.0):
                for pos in order:
                    t = put_text(ax, xy, text, pos, off=o, size=size, **kw)
                    if not _collides(ax, t, r, paths):
                        placed = t
                        break
                    t.remove()
                if placed:
                    break
            if not placed:
                put_text(ax, xy, text, order[0], off=off, size=size, **kw)


# ---------------------------------------------------------------------------
# 과학탐구 요소 (graph 의 elements 로 사용)
# ---------------------------------------------------------------------------
FILL = {"white": "white", "light": None, "gray": None, "dark": "0.45", "black": "black", "none": "none"}


def fill_color(name, default="white"):
    name = name or default
    if name == "light":
        return STYLE["gray_light"]
    if name == "gray":
        return STYLE["gray"]
    return FILL.get(name, name)


def _catmull(P, n=30):
    """점들을 지나는 부드러운 곡선 (uniform Catmull-Rom)"""
    P = np.asarray(P, float)
    if len(P) < 3:
        return P
    Q = np.vstack([2 * P[0] - P[1], P, 2 * P[-1] - P[-2]])
    out = []
    t = np.linspace(0, 1, n, endpoint=False)[:, None]
    for i in range(1, len(Q) - 2):
        p0, p1, p2, p3 = Q[i - 1], Q[i], Q[i + 1], Q[i + 2]
        out.append(
            0.5
            * (
                (2 * p1)
                + (-p0 + p2) * t
                + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t**2
                + (-p0 + 3 * p1 - 3 * p2 + p3) * t**3
            )
        )
    out.append(P[-1:])
    return np.vstack(out)


def k_smooth(ax, el, xlim, ylim):
    """주어진 점들을 지나는 매끄러운 정성적 곡선 (막전위, 체온 변화, 수온 연직 분포 등).
    corners: 꺾이는 점 인덱스(그 점에서 곡선을 끊었다 이어 뾰족하게)"""
    pts = [pt(q) for q in el["points"]]
    cuts = sorted(set(el.get("corners", [])))
    segs, start = [], 0
    for c in cuts + [len(pts) - 1]:
        segs.append(pts[start : c + 1])
        start = c
    for sgm in segs:
        C = _catmull(sgm)
        ax.plot(C[:, 0], C[:, 1], color="black", lw=lw_of(el), ls=ls_of(el), zorder=4, solid_capstyle="butt")
    if el.get("label"):
        put_text(ax, pt(el["label_at"]) if "label_at" in el else pts[-1], el["label"], el.get("label_pos", "e"))


def k_band(ax, el, xlim, ylim):
    """세로(또는 가로) 음영 띠: 자극 구간, 마찰 구간 그래프 표시 등"""
    if "x" in el:
        x0, x1 = (num(v) for v in el["x"])
        y0, y1 = (num(v) for v in el.get("y", ylim))
    else:
        y0, y1 = (num(v) for v in el["y"])
        x0, x1 = (num(v) for v in el.get("x_range", xlim))
    ax.add_patch(
        Rectangle(
            (x0, y0),
            x1 - x0,
            y1 - y0,
            facecolor=fill_color(el.get("fill"), "light"),
            edgecolor="none",
            hatch=el.get("hatch"),
            zorder=1,
        )
    )
    if el.get("label"):
        put_text(ax, ((x0 + x1) / 2, y1), el["label"], el.get("label_pos", "n"), off=2)


def k_legend(ax, el, xlim, ylim):
    """범례: items=[{style:'solid'|'dashed', text}] 또는 {marker:'o'|'s', fill, text}. dir='h'|'v'"""
    x, y = pt(el["at"])
    xr, yr = xlim[1] - xlim[0], ylim[1] - ylim[0]
    L = num(el.get("sample", 0.07 * xr))
    gap = num(el.get("gap", 0.36 * xr))
    dy = num(el.get("dy", 0.09 * yr))
    for i, it in enumerate(el["items"]):
        cx, cy = (x + i * gap, y) if el.get("dir", "h") == "h" else (x, y - i * dy)
        if "marker" in it:
            ax.plot(
                [cx + L / 2],
                [cy],
                marker=it["marker"],
                ms=3.5,
                mfc=fill_color(it.get("fill"), "black"),
                mec="black",
                mew=0.6,
                ls="none",
                zorder=6,
                clip_on=False,
            )
        elif "fill" in it:
            ax.add_patch(
                Rectangle(
                    (cx, cy - 0.25 * dy),
                    L,
                    0.5 * dy,
                    facecolor=fill_color(it["fill"]),
                    edgecolor="black",
                    lw=STYLE["lw_thin"],
                    hatch=it.get("hatch"),
                    zorder=6,
                    clip_on=False,
                )
            )
        else:
            ax.plot(
                [cx, cx + L],
                [cy, cy],
                color="black",
                lw=STYLE["lw_curve"] * 0.8,
                ls=ls_of(it),
                zorder=6,
                clip_on=False,
            )
        ax.annotate(
            it["text"],
            (cx + L, cy),
            xytext=(2, 0),
            textcoords="offset points",
            ha="left",
            va="center",
            fontsize=STYLE["small_pt"],
            annotation_clip=False,
            zorder=6,
        )


def k_layers(ax, el, xlim, ylim):
    """수평 층: 매질(굴절), 지층 단면, 해수층. bounds=[위, 경계1, ..., 아래] (위→아래)
    fills/hatches/labels는 층마다. label_x 위치에 층 이름. 지층 무늬: '..'(사암) '--'(셰일) '++'(석회암) 'oo'(역암)"""
    x0, x1 = (num(v) for v in el.get("x", xlim))
    b = [num(v) for v in el["bounds"]]
    n = len(b) - 1
    fills = el.get("fills", ["white"] * n)
    hatches = el.get("hatches", [None] * n)
    labels = el.get("labels", [None] * n)
    lx = num(el.get("label_x", x0 + 0.04 * (x1 - x0)))
    for i in range(n):
        top, bot = b[i], b[i + 1]
        ax.add_patch(
            Rectangle(
                (x0, bot),
                x1 - x0,
                top - bot,
                facecolor=fill_color(fills[i]),
                edgecolor="none",
                hatch=hatches[i],
                zorder=1,
            )
        )
        if labels[i]:
            ax.text(
                lx,
                (top + bot) / 2,
                labels[i],
                ha="left",
                va="center",
                zorder=6,
                gid="inner",
                bbox=dict(boxstyle="square,pad=0.12", facecolor="white", edgecolor="none") if hatches[i] else None,
            )
    for v in b if el.get("outer", True) else b[1:-1]:
        ax.plot([x0, x1], [v, v], color="black", lw=STYLE["lw_thin"], zorder=2)
    if el.get("sides", False):
        for xv in (x0, x1):
            ax.plot([xv, xv], [b[-1], b[0]], color="black", lw=STYLE["lw_thin"], zorder=2)


def k_ray(ax, el, xlim, ylim):
    """빛·입자의 경로: 꺾은선 + 각 구간 가운데 진행 방향 화살촉"""
    P = np.array([pt(q) for q in el["points"]])
    ax.plot(P[:, 0], P[:, 1], color="black", lw=lw_of(el), ls=ls_of(el), zorder=5)
    if el.get("arrows", True):
        for a, b in zip(P[:-1], P[1:]):
            m = a + (b - a) * 0.55
            d = (b - a) / np.linalg.norm(b - a) * 1e-3 * max(xlim[1] - xlim[0], 1)
            arrow(ax, tuple(m - d), tuple(m), lw=0.01, head=4.5)


def _unit(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    L = np.linalg.norm(b - a)
    u = (b - a) / L
    return a, b, L, u, np.array([-u[1], u[0]])


def k_spring(ax, el, xlim, ylim):
    """용수철: from→to, coils(감은 수), width(폭)"""
    a, b, L, u, nrm = _unit(pt(el["from"]), pt(el["to"]))
    k = int(el.get("coils", 8))
    w = num(el.get("width", 0.08 * L + 0.05))
    lead = L * el.get("lead", 0.12)
    pts = [a, a + u * lead]
    for i in range(2 * k):
        s = lead + (L - 2 * lead) * (i + 0.5) / (2 * k)
        pts.append(a + u * s + nrm * w * (1 if i % 2 == 0 else -1))
    pts += [b - u * lead, b]
    P = np.array(pts)
    ax.plot(P[:, 0], P[:, 1], color="black", lw=STYLE["lw_curve"] * 0.8, zorder=4, solid_joinstyle="miter")
    if el.get("label"):
        put_text(ax, tuple((a + b) / 2 + nrm * w), el["label"], el.get("label_pos", "n"))


def k_block(ax, el, xlim, ylim):
    """회전 가능한 물체: center, w, h, angle(도), label, fill"""
    c = np.array(pt(el["center"]))
    w, h = num(el["w"]), num(el["h"])
    t = math.radians(num(el.get("angle", 0)))
    R = np.array([[math.cos(t), -math.sin(t)], [math.sin(t), math.cos(t)]])
    corners = [c + R @ np.array(p) for p in ([-w / 2, -h / 2], [w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2])]
    ax.add_patch(
        Polygon(
            corners,
            closed=True,
            facecolor=fill_color(el.get("fill")),
            edgecolor="black",
            lw=STYLE["lw_curve"],
            hatch=el.get("hatch"),
            zorder=5,
        )
    )
    if el.get("label"):
        put_text(ax, tuple(c), el["label"], "c", off=0, inner=True)


def k_incline(ax, el, xlim, ylim):
    """빗면(직각삼각형): origin=아래 꼭짓점(각이 있는 쪽), length=밑변, angle=경사각(도), dir='right'|'left'
    angle_label로 각 표시. 빗면 위 물체는 block(angle=같은 각)으로 올린다."""
    x, y = pt(el["origin"])
    L = num(el["length"])
    th = math.radians(num(el["angle"]))
    s = 1 if el.get("dir", "right") == "right" else -1
    P = [(x, y), (x + s * L, y), (x + s * L, y + L * math.tan(th))]
    ax.add_patch(
        Polygon(
            P,
            closed=True,
            facecolor=fill_color(el.get("fill"), "white"),
            edgecolor="black",
            lw=STYLE["lw_curve"],
            hatch=el.get("hatch"),
            zorder=3,
        )
    )
    if el.get("angle_label"):
        r = L * 0.18
        d0, d1 = (0, math.degrees(th)) if s == 1 else (180 - math.degrees(th), 180)
        ax.add_patch(
            Arc((x, y), 2 * r, 2 * r, theta1=d0, theta2=d1, color="black", lw=STYLE["lw_guide"], zorder=5)
        )
        mid = math.radians((d0 + d1) / 2)
        put_text(ax, (x + 1.5 * r * math.cos(mid), y + 1.5 * r * math.sin(mid)), el["angle_label"], "c", off=0)


def k_pulley(ax, el, xlim, ylim):
    """도르래: center, r, mount=[x,y](천장 고정점, 선택)"""
    c = pt(el["center"])
    r = num(el["r"])
    if el.get("mount"):
        m = pt(el["mount"])
        ax.plot([c[0], m[0]], [c[1], m[1]], color="black", lw=STYLE["lw_curve"], zorder=3)
    ax.add_patch(Circle(c, r, facecolor="white", edgecolor="black", lw=STYLE["lw_curve"], zorder=4))
    ax.add_patch(Circle(c, r * 0.15, facecolor="black", edgecolor="black", lw=0, zorder=5))


def k_element(ax, el, xlim, ylim):
    """회로 소자 (from→to 사이에 놓고 양끝은 도선으로 잇는다).
    type: resistor | battery | cell | switch | lamp | diode | led | capacitor | meter
    size: 소자 길이(좌표 단위), label, label_pos('n' 등, 또는 'auto'), closed(스위치), text(meter 글자)"""
    a, b, L, u, nrm = _unit(pt(el["from"]), pt(el["to"]))
    s = num(el.get("size", min(L * 0.5, 1.2)))
    m = (a + b) / 2
    p0, p1 = m - u * s / 2, m + u * s / 2
    lw = STYLE["lw_curve"] * 0.85
    kind = el["type"]
    line = lambda *P, **kw: ax.plot(
        [q[0] for q in P],
        [q[1] for q in P],
        color="black",  # noqa: E731
        lw=kw.get("lw", lw),
        zorder=kw.get("z", 4),
        solid_capstyle="butt",
        solid_joinstyle="miter",
    )
    gap_ends = (p0, p1)
    if kind == "resistor":
        n = 6
        P = [p0]
        for i in range(n):
            P.append(p0 + u * s * (i + 0.5) / n + nrm * s * 0.16 * (1 if i % 2 == 0 else -1))
        P.append(p1)
        line(*P)
    elif kind in ("battery", "cell"):
        g = s * 0.12
        q0, q1 = m - u * g / 2, m + u * g / 2
        gap_ends = (q0, q1)
        line(q0 + nrm * s * 0.38, q0 - nrm * s * 0.38)  # 긴 판(+)
        line(q1 + nrm * s * 0.18, q1 - nrm * s * 0.18, lw=lw * 2.2)  # 짧은 판(-)
        if el.get("signs", False):
            put_text(ax, tuple(q0 + nrm * s * 0.38), "+", "n", off=1, size=STYLE["small_pt"])
    elif kind == "capacitor":
        g = s * 0.14
        q0, q1 = m - u * g / 2, m + u * g / 2
        gap_ends = (q0, q1)
        for q in (q0, q1):
            line(q + nrm * s * 0.3, q - nrm * s * 0.3, lw=lw * 1.2)
    elif kind == "switch":
        for q in (p0, p1):
            ax.add_patch(
                Circle(tuple(q), s * 0.05, facecolor="white", edgecolor="black", lw=STYLE["lw_thin"], zorder=6)
            )
        if el.get("closed"):
            line(p0, p1)
        else:
            t = math.radians(28)
            d = u * math.cos(t) + nrm * math.sin(t)
            line(p0, p0 + d * s * 0.95)
    elif kind == "lamp":
        r = s * 0.3
        gap_ends = (m - u * r, m + u * r)
        ax.add_patch(Circle(tuple(m), r, facecolor="white", edgecolor="black", lw=lw, zorder=5))
        k = r * 0.7071
        line(m + (u + nrm) * k, m - (u + nrm) * k, z=6)
        line(m + (u - nrm) * k, m - (u - nrm) * k, z=6)
    elif kind == "meter":
        r = s * 0.32
        gap_ends = (m - u * r, m + u * r)
        ax.add_patch(Circle(tuple(m), r, facecolor="white", edgecolor="black", lw=lw, zorder=5))
        ax.text(
            m[0],
            m[1],
            el.get("text", "A"),
            ha="center",
            va="center",
            fontsize=STYLE["small_pt"],
            zorder=6,
            gid="inner",
        )
    elif kind in ("diode", "led"):
        h = s * 0.3
        t0, t1 = m - u * h, m + u * h
        gap_ends = (t0, t1)
        ax.add_patch(
            Polygon(
                [tuple(t0 + nrm * h), tuple(t0 - nrm * h), tuple(t1)],
                closed=True,
                facecolor="black" if el.get("filled", False) else "white",
                edgecolor="black",
                lw=lw,
                zorder=5,
            )
        )
        line(t1 + nrm * h, t1 - nrm * h)
        if kind == "led":  # 빛이 나가는 두 화살표
            for k in (-0.25, 0.35):
                q = m + u * h * k + nrm * h * 1.1
                d = nrm * 0.8 + u * 0.6
                arrow(ax, tuple(q), tuple(q + d * h * 1.0), lw=STYLE["lw_thin"], head=3)
    else:
        raise ValueError(f"알 수 없는 회로 소자 type: {kind}")
    line(a, gap_ends[0])
    line(gap_ends[1], b)
    if el.get("label"):
        pos = el.get("label_pos", "auto")
        put_text(ax, tuple(m), el["label"], pos, off=el.get("label_off", 9))


def k_wire(ax, el, xlim, ylim):
    """도선: points 꺾은선, dots=[접점 좌표...] (연결점 ●)"""
    P = np.array([pt(q) for q in el["points"]])
    ax.plot(P[:, 0], P[:, 1], color="black", lw=STYLE["lw_curve"] * 0.85, zorder=4, solid_joinstyle="miter")
    for d in el.get("dots", []):
        draw_point(ax, pt(d), "filled")


def k_field(ax, el, xlim, ylim):
    """균일한 자기장·전기장 영역: at(왼쪽 아래), w, h, symbol 'x'(종이면에 들어감) | 'dot'(나옴) | 'none',
    spacing, border 'dashed'|'solid'|'none', fill, label"""
    x, y = pt(el["at"])
    w, h = num(el["w"]), num(el["h"])
    border = el.get("border", "solid")
    ax.add_patch(
        Rectangle(
            (x, y),
            w,
            h,
            facecolor=fill_color(el.get("fill"), "white") if el.get("fill") else "none",
            edgecolor="none" if border == "none" else "black",
            lw=STYLE["lw_thin"],
            ls=STYLE["dash"] if border == "dashed" else "-",
            zorder=1,
        )
    )
    sym = el.get("symbol", "x")
    sp = num(el.get("spacing", min(w, h) / 3))
    if sym != "none":
        nx, ny = max(1, int(round(w / sp))), max(1, int(round(h / sp)))
        for i in range(nx):
            for j in range(ny):
                cx, cy = x + (i + 0.5) * w / nx, y + (j + 0.5) * h / ny
                if sym == "x":
                    ax.plot([cx], [cy], marker="x", ms=3.2, mew=0.6, color="black", zorder=2)
                else:
                    ax.plot([cx], [cy], marker="o", ms=1.6, color="black", zorder=2)
    if el.get("label"):
        put_text(ax, (x + w / 2, y + h), el["label"], el.get("label_pos", "n"), off=2)


def k_charge(ax, el, xlim, ylim):
    """점전하·입자: at, r, sign('+','-',''), fill, label(아래)"""
    c = pt(el["at"])
    r = num(el.get("r", 0.3))
    ax.add_patch(
        Circle(
            c,
            r,
            facecolor=fill_color(el.get("fill")),
            edgecolor="black",
            lw=STYLE["lw_curve"] * 0.8,
            hatch=el.get("hatch"),
            zorder=5,
        )
    )
    if el.get("sign"):
        ax.text(
            c[0],
            c[1],
            {"+": "+", "-": "−"}.get(el["sign"], el["sign"]),
            ha="center",
            va="center",
            fontsize=STYLE["font_pt"],
            zorder=6,
            gid="inner",
            color="white" if el.get("fill") in ("black", "dark") else "black",
        )
    if el.get("label"):
        put_text(ax, (c[0], c[1] - r), el["label"], el.get("label_pos", "s"), off=2)


def k_particles(ax, el, xlim, ylim):
    """입자 모형(화학): items=[{at, r, fill('white'|'light'|'gray'|'black'), hatch, text}].
    bond=[[i,j],...] 은 두 입자 사이 결합선. 같은 r·fill이 반복되면 defaults로."""
    dft = el.get("defaults", {})
    items = el["items"]
    for i, j in el.get("bonds", []):
        a, b = pt(items[i]["at"]), pt(items[j]["at"])
        ax.plot([a[0], b[0]], [a[1], b[1]], color="black", lw=STYLE["lw_curve"], zorder=3)
    for it in items:
        it = {**dft, **it}
        c = pt(it["at"])
        r = num(it.get("r", 0.3))
        ax.add_patch(
            Circle(
                c,
                r,
                facecolor=fill_color(it.get("fill")),
                edgecolor="black",
                lw=STYLE["lw_thin"] * 1.3,
                hatch=it.get("hatch"),
                zorder=4,
            )
        )
        if it.get("text"):
            ax.text(
                c[0],
                c[1],
                it["text"],
                ha="center",
                va="center",
                fontsize=it.get("size", STYLE["small_pt"]),
                zorder=6,
                color="white" if it.get("fill") in ("black", "dark") else "black",
                gid="inner",
            )


def k_atom(ax, el, xlim, ylim):
    """전자 껍질 모형: at, shells=[2,8,1](껍질별 전자 수), nucleus='+11' 등, r0(핵 반지름), dr(껍질 간격).
    전자는 껍질마다 등간격, 4개 초과면 쌍으로 배치(교과서식)"""
    c = np.array(pt(el["at"]))
    r0 = num(el.get("r0", 0.48))
    dr = num(el.get("dr", 0.45))
    ax.add_patch(
        Circle(
            tuple(c),
            r0,
            facecolor=fill_color(el.get("nucleus_fill"), "light"),
            edgecolor="black",
            lw=STYLE["lw_thin"] * 1.3,
            zorder=4,
        )
    )
    if el.get("nucleus"):
        ax.text(
            c[0],
            c[1],
            el["nucleus"],
            ha="center",
            va="center",
            fontsize=STYLE["small_pt"] - 1.5,
            zorder=6,
            gid="inner",
        )
    for k, n in enumerate(el["shells"]):
        R = r0 + dr * (k + 1)
        ax.add_patch(Circle(tuple(c), R, facecolor="none", edgecolor="black", lw=STYLE["lw_thin"], zorder=3))
        if n <= 4:
            angs = [math.pi / 2 + 2 * math.pi * i / max(n, 1) for i in range(n)]
        else:
            angs = []
            npair = math.ceil(n / 2)
            for i in range(npair):
                base = math.pi / 2 + 2 * math.pi * i / 4 if npair <= 4 else math.pi / 2 + 2 * math.pi * i / npair
                d = 0.16 * dr / R * 2
                angs += [base - d, base + d] if 2 * (i + 1) <= n else [base]
        for t in angs:
            ax.plot(
                [c[0] + R * math.cos(t)], [c[1] + R * math.sin(t)], marker="o", ms=2.6, color="black", zorder=5
            )
    if el.get("label"):
        put_text(ax, (c[0], c[1] - r0 - dr * len(el["shells"])), el["label"], "s", off=3)


def k_box(ax, el, xlim, ylim):
    """글자 상자(반응 전/후 용기, 장치 이름 상자): at(왼쪽 아래), w, h, lines=[...], caption(아래)"""
    x, y = pt(el["at"])
    w, h = num(el["w"]), num(el["h"])
    ax.add_patch(
        Rectangle(
            (x, y),
            w,
            h,
            facecolor=fill_color(el.get("fill")),
            edgecolor="black",
            lw=STYLE["lw_curve"] * 0.8,
            zorder=3,
        )
    )
    lines = el.get("lines", [])
    for i, t in enumerate(lines):
        yy = y + h * (1 - (i + 0.5) / len(lines))
        if isinstance(t, list):  # [왼쪽, 오른쪽] 두 칸 (물질, 양)
            ax.text(
                x + w * 0.1, yy, t[0], ha="left", va="center", zorder=6, fontsize=STYLE["small_pt"], gid="inner"
            )
            ax.text(
                x + w * 0.92, yy, t[1], ha="right", va="center", zorder=6, fontsize=STYLE["small_pt"], gid="inner"
            )
        else:
            ax.text(x + w / 2, yy, t, ha="center", va="center", zorder=6, fontsize=STYLE["small_pt"], gid="inner")
    if el.get("caption"):
        put_text(ax, (x + w / 2, y), el["caption"], "s", off=3, size=STYLE["small_pt"])


def k_beaker(ax, el, xlim, ylim):
    """비커: at(바닥 왼쪽), w, h, level(용액 높이 비율 0~1), fill(용액), label(용액 안 글자), caption"""
    x, y = pt(el["at"])
    w, h = num(el["w"]), num(el["h"])
    lv = el.get("level", 0.6)
    ax.add_patch(
        Rectangle((x, y), w, h * lv, facecolor=fill_color(el.get("fill"), "light"), edgecolor="none", zorder=2)
    )
    lip = w * 0.06
    ax.plot(
        [x - lip, x, x, x + w, x + w, x + w + lip],
        [y + h + lip * 0.6, y + h, y, y, y + h, y + h + lip * 0.6],
        color="black",
        lw=STYLE["lw_curve"],
        zorder=4,
        solid_joinstyle="miter",
    )
    ax.plot([x, x + w], [y + h * lv, y + h * lv], color="black", lw=STYLE["lw_thin"], zorder=3)
    if el.get("label"):
        ax.text(
            x + w / 2,
            y + h * lv / 2,
            el["label"],
            ha="center",
            va="center",
            zorder=6,
            fontsize=STYLE["small_pt"],
            gid="inner",
        )
    if el.get("caption"):
        put_text(ax, (x + w / 2, y), el["caption"], "s", off=3, size=STYLE["small_pt"])


def k_sarcomere(ax, el, xlim, ylim):
    """근육 원섬유 마디(근절) 모식도: at(가운데 Z선 기준 왼쪽 Z선의 x, 가운데 y), L(근절 길이), A(A대 길이),
    actin(액틴 길이, Z선에서), h(높이), labels(True면 Z선·A대·H대 표시 없이 그림만; 치수는 dim으로 추가)"""
    x0, yc = pt(el["at"])
    L, A, act = num(el["L"]), num(el["A"]), num(el["actin"])
    h = num(el.get("h", 1.6))
    lw = STYLE["lw_curve"]
    for xz in (x0, x0 + L):  # Z선
        ax.plot([xz, xz], [yc - h / 2, yc + h / 2], color="black", lw=lw * 1.3, zorder=5)
    ax.plot([x0 + L / 2] * 2, [yc - h * 0.35, yc + h * 0.35], color="black", lw=STYLE["lw_thin"], zorder=5)  # M선
    nrow = 3
    for k in range(nrow):  # 마이오신(굵은 필라멘트)
        yy = yc + (k - 1) * h * 0.3
        xa = x0 + (L - A) / 2
        ax.add_patch(
            Rectangle(
                (xa, yy - h * 0.05), A, h * 0.1, facecolor="0.3", edgecolor="black", lw=STYLE["lw_thin"], zorder=4
            )
        )
    for k in range(nrow + 1):  # 액틴(가는 필라멘트)
        yy = yc + (k - 1.5) * h * 0.3
        for xs, sgn in ((x0, 1), (x0 + L, -1)):
            ax.plot([xs, xs + sgn * act], [yy, yy], color="black", lw=STYLE["lw_thin"] * 1.2, zorder=4)
    if el.get("bracket"):  # 구간 표시: [[x_from, x_to, 'A대'], ...] (위쪽 치수선)
        for i, (fa, fb, lab) in enumerate(el["bracket"]):
            yy = yc + h / 2 + h * 0.42 * (i + 1) - h * 0.15
            arrow(ax, (x0 + num(fa), yy), (x0 + num(fb), yy), lw=STYLE["lw_guide"], both=True, head=3)
            put_text(ax, (x0 + (num(fa) + num(fb)) / 2, yy), lab, "n", off=1, size=STYLE["small_pt"])


def k_star(ax, el, xlim, ylim):
    """천체 기호: kind='sun'(채운 원), 'star'(별 ★), 'earth'(작은 원), at, r, label"""
    c = pt(el["at"])
    r = num(el.get("r", 0.3))
    if el.get("type", "star") == "star":
        ax.plot([c[0]], [c[1]], marker="*", ms=r * 30, color="black", zorder=6)
    else:
        ax.add_patch(
            Circle(
                c,
                r,
                facecolor="black" if el.get("type") == "sun" else fill_color(el.get("fill")),
                edgecolor="black",
                lw=STYLE["lw_thin"] * 1.3,
                zorder=6,
            )
        )
    if el.get("label"):
        put_text(ax, c, el["label"], el.get("label_pos", "auto"), off=4)


def k_front(ax, el, xlim, ylim):
    """일기도 전선: points(꺾은선), type='cold'(삼각형) | 'warm'(반원), side=+1|-1(기호 방향), n(기호 수)"""
    P = np.array([pt(q) for q in el["points"]])
    ax.plot(P[:, 0], P[:, 1], color="black", lw=STYLE["lw_curve"], zorder=4)
    seg = np.diff(P, axis=0)
    lens = np.hypot(seg[:, 0], seg[:, 1])
    tot = lens.sum()
    n = int(el.get("n", 4))
    sz = num(el.get("size", tot / n * 0.35))
    side = el.get("side", 1)
    for k in range(n):
        d = tot * (k + 0.5) / n
        i = np.searchsorted(np.cumsum(lens), d)
        i = min(i, len(seg) - 1)
        d0 = d - (np.cumsum(lens)[i] - lens[i])
        u = seg[i] / lens[i]
        nrm = np.array([-u[1], u[0]]) * side
        base = P[i] + u * d0
        if el.get("type", "cold") == "cold":
            tri = [base - u * sz / 2, base + u * sz / 2, base + nrm * sz * 0.8]
            ax.add_patch(
                Polygon(
                    [tuple(q) for q in tri], closed=True, facecolor="black", edgecolor="black", lw=0.5, zorder=5
                )
            )
        else:
            ang0 = math.degrees(math.atan2(u[1], u[0]))
            from matplotlib.patches import Wedge

            ax.add_patch(
                Wedge(
                    tuple(base),
                    sz / 2,
                    ang0 if side > 0 else ang0 + 180,
                    ang0 + 180 if side > 0 else ang0 + 360,
                    facecolor="black",
                    edgecolor="black",
                    lw=0.5,
                    zorder=5,
                )
            )


GRAPH_KINDS.update(
    {
        "smooth": k_smooth,
        "band": k_band,
        "legend": k_legend,
        "layers": k_layers,
        "ray": k_ray,
        "spring": k_spring,
        "block": k_block,
        "incline": k_incline,
        "pulley": k_pulley,
        "element": k_element,
        "wire": k_wire,
        "field": k_field,
        "charge": k_charge,
        "particles": k_particles,
        "atom": k_atom,
        "box": k_box,
        "beaker": k_beaker,
        "sarcomere": k_sarcomere,
        "star": k_star,
        "front": k_front,
    }
)


# ---------------------------------------------------------------------------
# type: pedigree (가계도, 생명과학)
# ---------------------------------------------------------------------------
def _person(ax, x, y, p, s):
    fill = p.get("fill", "black" if p.get("affected") else "white")
    kw = dict(
        facecolor=fill_color(fill), edgecolor="black", lw=STYLE["lw_curve"] * 0.85, hatch=p.get("hatch"), zorder=4
    )
    if p.get("sex", "M") == "M":
        ax.add_patch(Rectangle((x - s / 2, y - s / 2), s, s, **kw))
    else:
        ax.add_patch(Circle((x, y), s / 2, **kw))
    if p.get("half"):  # 두 형질을 반반으로 나타낼 때: 'left'|'right' 반쪽만 칠함
        ax.add_patch(
            Rectangle(
                (x - s / 2 if p["half"] == "left" else x, y - s / 2),
                s / 2,
                s,
                facecolor=fill_color(p.get("half_fill", "black")),
                edgecolor="none",
                zorder=5,
                clip_path=ax.patches[-1],
            )
        )
    return fill


def _pedigree_check(spec):
    """가계도 입력 오류(그림은 그려지지만 유전 관계가 틀어지는 것)를 찾는다."""
    ind, w = spec["individuals"], []
    couples = [tuple(c) for c in spec.get("couples", [])]
    for a, b in couples:
        for k in (a, b):
            if k not in ind:
                raise ValueError(f"가계도: couples의 {k!r}가 individuals에 없음")
        if ind[a].get("sex") == ind[b].get("sex"):
            w.append(f"가계도: 부부 {a}-{b}의 성별이 같음 → sex 확인")
        if ind[a].get("gen") != ind[b].get("gen"):
            w.append(f"가계도: 부부 {a}-{b}의 세대(gen)가 다름")
    has_parents = set()
    for f in spec.get("families", []):
        pa = tuple(f["parents"])
        if pa not in couples and pa[::-1] not in couples:
            w.append(f"가계도: families의 부모 {pa[0]}-{pa[1]}가 couples에 없음")
        for k in f["kids"]:
            if k not in ind:
                raise ValueError(f"가계도: kids의 {k!r}가 individuals에 없음")
            if ind[k].get("gen") != ind[pa[0]].get("gen", 0) + 1:
                w.append(f"가계도: {k}의 세대가 부모 다음 세대가 아님")
            has_parents.add(k)
    in_couple = {k for c in couples for k in c}
    top = min(v.get("gen", 1) for v in ind.values())
    for k, v in ind.items():
        if v.get("gen", 1) > top and k not in has_parents and k not in in_couple:
            w.append(f"가계도: {k}가 누구와도 연결되지 않음 → families/couples 확인")
    return w


def render_pedigree(ax, spec):
    """individuals: {id: {sex:'M'|'F', gen:1.., x:가로 위치, affected, fill, hatch, label}},
    couples: [[a,b],...], families: [{parents:[a,b], kids:[...]}], legend: [{sex, fill|affected, text}]"""
    ax.axis("off")
    ax.set_aspect("equal")
    s = spec.get("size", 1.0)
    gy = spec.get("gen_gap", 3.0)
    ind = spec["individuals"]
    ax._sfig_warns = _pedigree_check(spec)
    pos = {k: (num(v["x"]), -num(v["gen"]) * gy) for k, v in ind.items()}
    lw = STYLE["lw_curve"] * 0.8
    for a, b in spec.get("couples", []):
        (xa, ya), (xb, yb) = pos[a], pos[b]
        ax.plot([min(xa, xb) + s / 2, max(xa, xb) - s / 2], [ya, yb], color="black", lw=lw, zorder=3)
    for f in spec.get("families", []):
        (xa, ya), (xb, _) = pos[f["parents"][0]], pos[f["parents"][1]]
        mx = (xa + xb) / 2
        kids = [pos[k] for k in f["kids"]]
        ybar = ya - gy / 2
        ax.plot([mx, mx], [ya, ybar], color="black", lw=lw, zorder=3)
        xs = [k[0] for k in kids] + [mx]
        ax.plot([min(xs), max(xs)], [ybar, ybar], color="black", lw=lw, zorder=3)
        for kx, ky in kids:
            ax.plot([kx, kx], [ybar, ky + s / 2], color="black", lw=lw, zorder=3)
    for k, p in ind.items():
        x, y = pos[k]
        _person(ax, x, y, p, s)
        lab = p.get("label", k)
        if lab:
            ax.annotate(
                lab,
                (x, y - s / 2),
                xytext=(0, -2),
                textcoords="offset points",
                ha="center",
                va="top",
                fontsize=STYLE["small_pt"],
                zorder=6,
            )
    if spec.get("legend"):
        xs_all = [v[0] for v in pos.values()]
        ys_all = [v[1] for v in pos.values()]
        lx = max(xs_all) + s * 2.2
        top = max(ys_all) + s / 2
        dy = s * 1.25
        for i, it in enumerate(spec["legend"]):
            y = top - s * 0.5 - i * dy
            _person(ax, lx, y, {"sex": it.get("sex", "M"), **it}, s * 0.75)
            ax.annotate(
                it["text"],
                (lx + s * 0.5, y),
                xytext=(2, 0),
                textcoords="offset points",
                ha="left",
                va="center",
                fontsize=STYLE["small_pt"],
                zorder=6,
            )
    ax.autoscale_view()
    ax.margins(0.06)


# ---------------------------------------------------------------------------
# 사회탐구 요소: chart 확장(기후 그래프, 인구 피라미드, 누적 막대, 원그래프, 산점도, 점 그래프),
# type ternary(삼각 그래프), timeline(연표), map(지도)
# ---------------------------------------------------------------------------
SOC_FILLS = [
    ("white", None),
    ("dark", None),
    ("white", "...."),
    ("light", None),
    ("white", "////"),
    ("black", None),
    ("white", "xxxx"),
]


def _series_style(i, s):
    if "fill" in s or "hatch" in s:
        return fill_color(s.get("fill", "white")), s.get("hatch")
    f, h = SOC_FILLS[i % len(SOC_FILLS)]
    return fill_color(f), h


def _chart_axes(ax, spec, left=True):
    for k, sp in ax.spines.items():
        sp.set_linewidth(STYLE["lw_axis"])
    ax.spines["top"].set_visible(spec.get("frame", False))
    ax.spines["right"].set_visible(spec.get("frame", False))
    ax.tick_params(
        width=STYLE["lw_axis"], length=2.5, labelsize=STYLE["small_pt"], direction=spec.get("tick_dir", "out")
    )


def _chart_finish(ax, spec, handles=None):
    if "yticks" in spec:
        ticks = spec["yticks"]
        cats = spec.get("categories")
        if cats and spec.get("horizontal") and all(isinstance(v, int) and 0 <= v < len(cats) for v in ticks):
            ax.set_yticks(ticks, [cats[v] for v in ticks])
        else:
            ax.set_yticks(ticks)
    if "xticks" in spec:
        ticks = spec["xticks"]
        cats = spec.get("categories")
        if cats and not spec.get("horizontal") and all(isinstance(v, int) and 0 <= v < len(cats) for v in ticks):
            ax.set_xticks(ticks, [cats[v] for v in ticks])
        else:
            ax.set_xticks(ticks)
    if "xlim" in spec:
        ax.set_xlim(*spec["xlim"])
    if "ylim" in spec:
        ax.set_ylim(*spec["ylim"])
    if spec.get("yunit"):  # 사탐식 단위 표기: y축 위 '(%)'
        ax.annotate(
            spec["yunit"],
            (0, 1),
            xycoords="axes fraction",
            xytext=(-3, 4),
            textcoords="offset points",
            ha="right",
            va="bottom",
            fontsize=STYLE["small_pt"] - 0.5,
        )
    if spec.get("xunit"):
        ax.annotate(
            spec["xunit"],
            (1, 0),
            xycoords="axes fraction",
            xytext=(9, -4),
            textcoords="offset points",
            ha="left",
            va="top",
            fontsize=STYLE["small_pt"] - 0.5,
        )
    if spec.get("ylabel"):
        if spec.get("y_stack"):
            ax.set_ylabel(
                stack_label(spec["ylabel"]),
                rotation=0,
                ha="right",
                va="center",
                linespacing=1.0,
                fontsize=STYLE["small_pt"],
                labelpad=4,
            )
        else:
            ax.set_ylabel(spec["ylabel"], fontsize=STYLE["small_pt"])
    if spec.get("xlabel"):
        ax.set_xlabel(spec["xlabel"], fontsize=STYLE["small_pt"])
    if spec.get("title"):
        ax.set_title(spec["title"], fontsize=STYLE["font_pt"], pad=8)
    if spec.get("grid"):
        g = spec["grid"]
        if g in (True, "y", "both"):
            ax.yaxis.grid(True, lw=STYLE["lw_thin"] * 0.8, color="0.55", ls=STYLE["dash"], zorder=0)
        if g in ("x", "both"):
            ax.xaxis.grid(True, lw=STYLE["lw_thin"] * 0.8, color="0.55", ls=STYLE["dash"], zorder=0)
        ax.set_axisbelow(True)
    if handles and spec.get("legend", True):
        leg = ax.legend(
            handles=handles,
            loc=spec.get("legend_loc", "upper right"),
            fontsize=STYLE["small_pt"] - 1,
            frameon=True,
            fancybox=False,
            edgecolor="black",
            ncol=spec.get("legend_ncol", len(handles)),
            handlelength=1.3,
            borderpad=0.3,
            columnspacing=1.0,
            bbox_to_anchor=spec.get("legend_anchor"),
        )
        leg.get_frame().set_linewidth(STYLE["lw_thin"])
    if spec.get("source"):
        ax.annotate(
            spec["source"],
            (1, 0),
            xycoords="axes fraction",
            xytext=(0, -spec.get("source_off", 16)),
            textcoords="offset points",
            ha="right",
            va="top",
            fontsize=STYLE["small_pt"] - 1,
        )


def chart_climate(ax, spec):
    """기후 그래프: 월 강수량 막대(오른쪽 축, mm) + 월 평균 기온 꺾은선(왼쪽 축, ℃)"""
    from matplotlib.lines import Line2D

    categories = spec.get("categories", list(range(1, 13)))
    m = np.arange(1, len(categories) + 1)
    _chart_axes(ax, {**spec, "frame": True})
    ax2 = ax.twinx()
    for sp in ax2.spines.values():
        sp.set_linewidth(STYLE["lw_axis"])
    ax2.tick_params(width=STYLE["lw_axis"], length=2.5, labelsize=STYLE["small_pt"])
    ax2.bar(
        m,
        spec["precip"],
        0.62,
        facecolor=fill_color(spec.get("bar_fill", "light")),
        edgecolor="black",
        lw=STYLE["lw_thin"],
        zorder=2,
    )
    ax.set_zorder(ax2.get_zorder() + 1)
    ax.patch.set_visible(False)
    if spec.get("temp_style", "line") == "line":
        ax.plot(m, spec["temp"], color="black", lw=STYLE["lw_curve"], marker="o", ms=2.6, zorder=4)
    else:
        ax.plot(m, spec["temp"], ls="none", marker="o", ms=3, color="black", zorder=4)
    ax.set_xlim(0.4, len(m) + 0.6)
    step = 2 if spec.get("sparse_months", len(m) == 12) else 1
    ax.set_xticks(m[::step], categories[::step])
    ax.set_ylim(*spec.get("temp_range", [-20, 40]))
    ax2.set_ylim(*spec.get("precip_range", [0, 600]))
    if "temp_ticks" in spec:
        ax.set_yticks(spec["temp_ticks"])
    if "precip_ticks" in spec:
        ax2.set_yticks(spec["precip_ticks"])
    ax.annotate(
        "(℃)",
        (0, 1),
        xycoords="axes fraction",
        xytext=(-2, 4),
        textcoords="offset points",
        ha="right",
        va="bottom",
        fontsize=STYLE["small_pt"] - 0.5,
    )
    ax.annotate(
        "(mm)",
        (1, 1),
        xycoords="axes fraction",
        xytext=(2, 4),
        textcoords="offset points",
        ha="left",
        va="bottom",
        fontsize=STYLE["small_pt"] - 0.5,
    )
    ax.annotate(
        spec.get("xunit", "" if "categories" in spec else "(월)"),
        (1, 0),
        xycoords="axes fraction",
        xytext=(3, -7),
        textcoords="offset points",
        ha="left",
        va="top",
        fontsize=STYLE["small_pt"] - 0.5,
    )
    if spec.get("zero_line", True):
        ax.axhline(0, color="black", lw=STYLE["lw_thin"], ls=STYLE["dash"], zorder=1)
    if spec.get("title"):
        ax.set_title(spec["title"], fontsize=STYLE["font_pt"], pad=10)
    if spec.get("legend", False):
        h = [
            Line2D([], [], color="black", marker="o", ms=2.6, lw=STYLE["lw_curve"], label="기온"),
            Rectangle(
                (0, 0),
                1,
                1,
                facecolor=fill_color(spec.get("bar_fill", "light")),
                edgecolor="black",
                lw=STYLE["lw_thin"],
                label="강수량",
            ),
        ]
        ax.legend(
            handles=h,
            loc=spec.get("legend_loc", "upper left"),
            bbox_to_anchor=spec.get("legend_anchor"),
            fontsize=STYLE["small_pt"] - 1,
            frameon=False,
            ncol=spec.get("legend_ncol", 2),
            handlelength=1.2,
        )


def chart_pyramid(ax, spec):
    """인구 피라미드: groups(아래→위 연령층), male/female(%) . compare_male/compare_female 이면 점선 윤곽 비교"""
    g = spec["groups"]
    y = np.arange(len(g))
    _chart_axes(ax, spec)
    ax.spines["left"].set_visible(False)
    ax.barh(
        y,
        -np.asarray(spec["male"], float),
        1.0,
        facecolor=fill_color(spec.get("fill", "light")),
        edgecolor="black",
        lw=STYLE["lw_thin"],
        zorder=2,
    )
    ax.barh(
        y,
        spec["female"],
        1.0,
        facecolor=fill_color(spec.get("fill", "light")),
        edgecolor="black",
        lw=STYLE["lw_thin"],
        zorder=2,
    )
    for key, sgn in (("compare_male", -1), ("compare_female", 1)):
        if key in spec:
            v = sgn * np.asarray(spec[key], float)
            xs = np.repeat(v, 2)
            ys = np.ravel([[yy - 0.5, yy + 0.5] for yy in y])
            ax.plot(xs, ys, color="black", lw=STYLE["lw_curve"], ls=STYLE["dash"], zorder=3)
    ax.axvline(0, color="black", lw=STYLE["lw_axis"], zorder=4)
    xmax = spec.get(
        "xmax",
        max(max(spec[k]) for k in ("male", "female", "compare_male", "compare_female") if k in spec) * 1.15 or 1,
    )
    ax.set_xlim(-xmax, xmax)
    ticks = spec.get("xticks", list(np.linspace(-xmax, xmax, 5)))
    ax.set_xticks(ticks, [f"{abs(t):g}" for t in ticks])
    ax.set_yticks(y, g)
    ax.set_ylim(-0.5, len(g) - 0.5)
    ax.tick_params(axis="y", length=0)
    ax.annotate(
        spec.get("left_label", "남"),
        (0.25, 1),
        xycoords="axes fraction",
        xytext=(0, 3),
        textcoords="offset points",
        ha="center",
        va="bottom",
        fontsize=STYLE["small_pt"],
    )
    ax.annotate(
        spec.get("right_label", "여"),
        (0.75, 1),
        xycoords="axes fraction",
        xytext=(0, 3),
        textcoords="offset points",
        ha="center",
        va="bottom",
        fontsize=STYLE["small_pt"],
    )
    ax.annotate(
        spec.get("xunit", "(%)" if spec.get("percent", True) else ""),
        (1, 0),
        xycoords="axes fraction",
        xytext=(7, -4),
        textcoords="offset points",
        ha="left",
        va="top",
        fontsize=STYLE["small_pt"] - 0.5,
    )
    ax.annotate(
        spec.get("yunit", "(세)"),
        (0, 1),
        xycoords="axes fraction",
        xytext=(-3, 3),
        textcoords="offset points",
        ha="right",
        va="bottom",
        fontsize=STYLE["small_pt"] - 0.5,
    )
    if spec.get("title"):
        ax.set_title(spec["title"], fontsize=STYLE["font_pt"], pad=14)
    if spec.get("source"):
        ax.annotate(
            spec["source"],
            (1, 0),
            xycoords="axes fraction",
            xytext=(0, -spec.get("source_off", 19)),
            textcoords="offset points",
            ha="right",
            va="top",
            fontsize=STYLE["small_pt"] - 1,
        )


def chart_stacked(ax, spec):
    """누적 막대 (percent=true면 100% 기준). horizontal=true면 가로 막대. 칸 안 값 표시 value_labels"""
    cats = spec["categories"]
    x = np.arange(len(cats))
    _chart_axes(ax, spec)
    vals = np.array([s["values"] for s in spec["series"]], float)
    if spec.get("percent"):
        vals = vals / vals.sum(axis=0) * 100
    base = np.zeros(len(cats))
    handles = []
    w = spec.get("bar_width", 0.55)
    for i, (s, v) in enumerate(zip(spec["series"], vals)):
        fc, hatch = _series_style(i, s)
        if spec.get("horizontal"):
            bars = ax.barh(
                x,
                v,
                w,
                left=base,
                facecolor=fc,
                edgecolor="black",
                hatch=hatch,
                lw=STYLE["lw_thin"],
                label=s.get("name"),
                zorder=3,
            )
        else:
            bars = ax.bar(
                x,
                v,
                w,
                bottom=base,
                facecolor=fc,
                edgecolor="black",
                hatch=hatch,
                lw=STYLE["lw_thin"],
                label=s.get("name"),
                zorder=3,
            )
        handles.append(bars)
        if spec.get("value_labels"):
            for xi, b0, vv in zip(x, base, v):
                if vv <= 0:
                    continue
                cx, cy = (b0 + vv / 2, xi) if spec.get("horizontal") else (xi, b0 + vv / 2)
                ax.text(
                    cx,
                    cy,
                    f"{vv:g}",
                    ha="center",
                    va="center",
                    fontsize=STYLE["small_pt"] - 1,
                    zorder=5,
                    color="white" if fc in ("black", "0.45") else "black",
                    bbox=dict(boxstyle="square,pad=0.08", facecolor="white", edgecolor="none") if hatch else None,
                )
        base = base + v
    if spec.get("horizontal"):
        ax.set_yticks(x, cats)
        ax.invert_yaxis()
        if spec.get("percent"):
            ax.set_xlim(0, 100)
    else:
        ax.set_xticks(x, cats)
        if spec.get("percent"):
            ax.set_ylim(0, 100)
    if "legend_loc" not in spec and "legend_anchor" not in spec:  # 누적 막대는 위가 꽉 차므로 범례를 그래프 위로
        spec = dict(spec, legend_loc="lower center", legend_anchor=[0.5, 1.03])
    _chart_finish(ax, spec, handles)


def chart_pie(ax, spec):
    """원그래프: values, labels(조각 안), fills/hatches(조각별), donut, start(시작 각, 기본 90 시계 방향)"""
    v = spec["values"]
    n = len(v)
    styles = []
    for i in range(n):
        fc, h = _series_style(i, {})
        if "fills" in spec:
            fc, h = fill_color(spec["fills"][i]), None
        if "hatches" in spec:
            h = spec["hatches"][i]
        styles.append((fc, h))
    hole = spec.get("donut", False)
    ratio = (0.55 if hole else 0) if type(hole) is bool else num(hole)
    wedges, _ = ax.pie(
        v,
        startangle=spec.get("start", 90),
        counterclock=False,
        colors=[s[0] for s in styles],
        wedgeprops=dict(edgecolor="black", linewidth=STYLE["lw_thin"], width=1 - ratio if ratio else None),
    )
    for wdg, (fc, h) in zip(wedges, styles):
        if h:
            wdg.set_hatch(h)
    labels = spec.get("labels", [])
    r = (1 + ratio) / 2 if ratio else 0.62
    for wdg, lab, (fc, h) in zip(wedges, labels, styles):
        if not lab:
            continue
        t = math.radians((wdg.theta1 + wdg.theta2) / 2)
        ax.text(
            r * math.cos(t),
            r * math.sin(t),
            lab,
            ha="center",
            va="center",
            fontsize=STYLE["small_pt"] - 0.5,
            color="white" if not h and fc in ("black", "0.45") else "black",
            zorder=5,
            bbox=dict(boxstyle="square,pad=0.08", facecolor="white", edgecolor="none") if h else None,
        )
    if spec.get("center_text"):
        ax.text(0, 0, spec["center_text"], ha="center", va="center", fontsize=STYLE["small_pt"])
    ax.set_aspect("equal")
    if spec.get("title"):
        ax.set_title(spec["title"], fontsize=STYLE["font_pt"], pad=4)
    if spec.get("legend_items") and spec.get("legend", True):
        hs = [
            Rectangle((0, 0), 1, 1, facecolor=s[0], hatch=s[1], edgecolor="black", lw=STYLE["lw_thin"], label=t)
            for s, t in zip(styles, spec["legend_items"])
        ]
        ax.legend(
            handles=hs,
            loc=spec.get("legend_loc", "center left"),
            ncol=spec.get("legend_ncol", 1),
            bbox_to_anchor=spec.get("legend_anchor", (1.0, 0.5)),
            fontsize=STYLE["small_pt"] - 1,
            frameon=False,
            handlelength=1.2,
        )


def chart_scatter(ax, spec):
    """산점도: points=[{x,y,label,fill('black'|'white'),marker,pos}], quadrant=[x0,y0](점선 사분면), diag(y=x 점선)"""
    _chart_axes(ax, spec)
    for p in spec["points"]:
        ax.plot(
            [p["x"]],
            [p["y"]],
            ls="none",
            marker=p.get("marker", "o"),
            ms=p.get("size", 3.4),
            mfc=fill_color(p.get("fill", "black")),
            mec="black",
            mew=0.6,
            zorder=4,
            clip_on=False,
        )
        if p.get("label"):
            put_text(ax, (p["x"], p["y"]), p["label"], p.get("pos", "auto"), off=3)
    kw = dict(color="black", lw=STYLE["lw_guide"], ls=STYLE["dash"], zorder=1, gid="bg")
    if spec.get("quadrant"):
        x0, y0 = spec["quadrant"]
        ax.axvline(x0, **kw)
        ax.axhline(y0, **kw)
    if spec.get("diag"):
        lo = max(ax.get_xlim()[0], ax.get_ylim()[0]) if "xlim" not in spec else spec["xlim"][0]
        hi = spec.get("xlim", [0, 100])[1]
        ax.plot([lo, hi], [lo, hi], **kw)
    _chart_finish(ax, spec)


def chart_dot(ax, spec):
    """점 그래프(범주별 여러 지표): categories, series=[{name, values, marker('^','o','s','D'), fill}]"""
    from matplotlib.lines import Line2D

    cats = spec["categories"]
    x = np.arange(len(cats))
    _chart_axes(ax, {**spec, "frame": True})
    markers = ["^", "o", "s", "D", "v"]
    handles = []
    for i, s in enumerate(spec["series"]):
        mk = s.get("marker", markers[i % 5])
        fc = fill_color(s.get("fill", ["black", "white", "light", "black", "white"][i % 5]))
        ax.plot(x, s["values"], ls="none", marker=mk, ms=3.6, mfc=fc, mec="black", mew=0.6, zorder=4)
        handles.append(Line2D([], [], ls="none", marker=mk, ms=3.6, mfc=fc, mec="black", mew=0.6, label=s["name"]))
    for xi in x[:-1]:
        ax.axvline(xi + 0.5, color="black", lw=STYLE["lw_thin"] * 0.8, zorder=1, gid="bg")
    ax.set_xlim(-0.5, len(cats) - 0.5)
    ax.set_xticks(x, cats)
    ax.tick_params(axis="x", length=0)
    spec = {"legend_loc": "lower center", "legend_anchor": (0.5, 1.02), **spec}
    _chart_finish(ax, spec, handles)


CHART_KINDS = {
    "climate": chart_climate,
    "pyramid": chart_pyramid,
    "stacked": chart_stacked,
    "pie": chart_pie,
    "scatter": chart_scatter,
    "dot": chart_dot,
}


def k_grid(ax, el, xlim, ylim):
    """점선 격자: x=[...], y=[...] (수요·공급 그래프 등)"""
    kw = dict(color="black", lw=STYLE["lw_guide"] * 0.8, ls=STYLE["dash"], zorder=1, gid="bg")
    for v in el.get("x", []):
        ax.plot([num(v)] * 2, el.get("yrange", ylim), **kw)
    for v in el.get("y", []):
        ax.plot(el.get("xrange", xlim), [num(v)] * 2, **kw)


def k_callout(ax, el, xlim, ylim):
    """설명 상자 + 지시선: at(가리킬 점), box(상자 가운데), text(여러 줄 \\n), width_pt"""
    p, b = pt(el["at"]), pt(el["box"])
    ax.plot([p[0], b[0]], [p[1], b[1]], color="black", lw=STYLE["lw_thin"], zorder=5)
    ax.text(
        b[0],
        b[1],
        el["text"],
        ha="center",
        va="center",
        fontsize=el.get("size", STYLE["small_pt"] - 0.5),
        linespacing=1.25,
        zorder=7,
        gid="inner",
        bbox=dict(boxstyle="square,pad=0.35", facecolor="white", edgecolor="black", lw=STYLE["lw_thin"]),
    )


GRAPH_KINDS.update({"grid": k_grid, "callout": k_callout})


# ---------------------------------------------------------------------------
# type: ternary (삼각 그래프: 산업 구조, 연령층 구성 등)
# ---------------------------------------------------------------------------
def render_ternary(ax, spec):
    """axes=[A, B, C] 이름(각 꼭짓점 쪽이 100%): A 왼쪽 아래, B 오른쪽 아래, C 위.
    points=[{a,b,c,label,fill,pos}], step(격자 간격, 기본 20), arrows=[[p_from_index, p_to_index]](변화 화살표)"""
    ax.axis("off")
    ax.set_aspect("equal")
    h = math.sqrt(3) / 2

    def xy(a, b, c):
        s = a + b + c
        return ((b + c / 2) / s, h * c / s)

    ax._sfig_warns = [
        f"삼각 그래프: {p.get('label', i)}의 a+b+c = {p['a'] + p['b'] + p['c']:g} (100이어야 함)"
        for i, p in enumerate(spec.get("points", []))
        if abs(p["a"] + p["b"] + p["c"] - 100) > 0.5
    ]
    tri = [xy(100, 0, 0), xy(0, 100, 0), xy(0, 0, 100)]
    ax.add_patch(Polygon(tri, closed=True, facecolor="none", edgecolor="black", lw=STYLE["lw_curve"], zorder=3))
    st = spec.get("step", 20)
    kw = dict(color="black", lw=STYLE["lw_thin"] * 0.8, ls=STYLE["dash"], zorder=1, gid="bg")
    for v in range(st, 100, st):
        ax.plot(*zip(xy(v, 100 - v, 0), xy(v, 0, 100 - v)), **kw)  # A = v
        ax.plot(*zip(xy(100 - v, v, 0), xy(0, v, 100 - v)), **kw)  # B = v
        ax.plot(*zip(xy(100 - v, 0, v), xy(0, 100 - v, v)), **kw)  # C = v
        fs = STYLE["small_pt"] - 1.5
        # 눈금 숫자: A는 왼쪽 변(A-C), B는 아랫변, C는 오른쪽 변
        x1, y1 = xy(v, 0, 100 - v)
        ax.text(x1 - 0.035, y1, f"{v}", ha="right", va="center", fontsize=fs, gid="inner")
        x2, y2 = xy(100 - v, v, 0)
        ax.text(x2, y2 - 0.035, f"{v}", ha="center", va="top", fontsize=fs, gid="inner")
        x3, y3 = xy(0, 100 - v, v)
        ax.text(x3 + 0.035, y3, f"{v}", ha="left", va="center", fontsize=fs, gid="inner")
    names = spec.get("axes", ["A(%)", "B(%)", "C(%)"])
    ax.text(
        0.25 - 0.21,
        h / 2 + 0.12,
        names[0],
        rotation=60,
        ha="center",
        va="center",
        fontsize=STYLE["small_pt"],
        gid="inner",
    )
    ax.text(0.5, -0.10, names[1], ha="center", va="top", fontsize=STYLE["small_pt"], gid="inner")
    ax.text(
        0.75 + 0.21,
        h / 2 + 0.12,
        names[2],
        rotation=-60,
        ha="center",
        va="center",
        fontsize=STYLE["small_pt"],
        gid="inner",
    )
    P = []
    for p in spec.get("points", []):
        q = xy(p["a"], p["b"], p["c"])
        P.append(q)
        ax.plot(
            [q[0]],
            [q[1]],
            ls="none",
            marker=p.get("marker", "o"),
            ms=3.4,
            mfc=fill_color(p.get("fill", "black")),
            mec="black",
            mew=0.6,
            zorder=5,
        )
        if p.get("label"):
            put_text(
                ax,
                q,
                p["label"],
                p.get("pos", "auto"),
                off=p.get("off", 3),
                path_effects=[patheffects.withStroke(linewidth=2.1, foreground="white")],
            )
    for i, j in spec.get("arrows", []):
        arrow(ax, P[i], P[j], lw=STYLE["lw_thin"] * 1.2, head=4)
    ax.set_xlim(-0.26, 1.26)
    ax.set_ylim(-0.18, h + 0.06)


# ---------------------------------------------------------------------------
# type: timeline (연표)
# ---------------------------------------------------------------------------
def render_timeline(ax, spec):
    """start, end(연도), ticks=[{at, label(아래, 보통 연도), event(위)}],
    periods=[{from, to, label, level}](위쪽 괄호 구간: (가)(나)), arrow(오른쪽 화살표, 기본 true)"""
    ax.axis("off")
    s0, s1 = num(spec["start"]), num(spec["end"])
    L = s1 - s0
    if spec.get("arrow", True):
        arrow(ax, (s0, 0), (s1 + L * 0.03, 0), lw=STYLE["lw_curve"])
    else:
        ax.plot([s0, s1], [0, 0], color="black", lw=STYLE["lw_curve"])
    for period in spec.get("periods", []):
        if period.get("fill"):
            ax.axvspan(
                num(period["from"]), num(period["to"]), facecolor=fill_color(period["fill"]), zorder=0, gid="bg"
            )
    for t in spec.get("ticks", []):
        x = num(t["at"])
        ax.plot([x, x], [-0.12, 0.12], color="black", lw=STYLE["lw_curve"], zorder=4)
        if t.get("label") is not None:
            ax.annotate(
                str(t["label"]),
                (x, -0.12),
                xytext=(0, -2),
                textcoords="offset points",
                ha="center",
                va="top",
                fontsize=STYLE["small_pt"],
            )
        if t.get("event"):
            ax.annotate(
                t["event"],
                (x, 0.12),
                xytext=(0, 2),
                textcoords="offset points",
                ha="center",
                va="bottom",
                fontsize=STYLE["small_pt"] - 0.5,
                linespacing=1.1,
            )
    ax.set_xlim(s0 - L * 0.04, s1 + L * 0.06)
    ax.set_ylim(-0.9, spec.get("top", 2.0))
    periods = spec.get("periods", [])
    if not periods:
        return
    # 괄호 높이는 사건 글자 위쪽(pt 단위)에서 시작해 level마다 한 줄씩 올린다 → 글자와 겹치지 않음
    fig = ax.figure
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    y0 = ax.transData.transform((s0, 0))[1]
    tops = [t.get_window_extent(r).y1 for t in ax.texts]
    base = max(8, (max(tops) - y0) * 72 / fig.dpi + 4) if tops else 8
    step = STYLE["font_pt"] * 1.45 + 3
    lvl, ends = {}, []
    for i in sorted(
        range(len(periods)), key=lambda k: num(periods[k]["from"])
    ):  # level 생략 시 겹치는 구간은 자동으로 위층
        p = periods[i]
        lv = (
            p["level"]
            if p.get("level") is not None
            else next((k for k, e in enumerate(ends) if e <= num(p["from"])), len(ends))
        )
        while len(ends) <= lv:
            ends.append(-1e18)
        ends[lv] = max(ends[lv], num(p["to"]))
        lvl[i] = lv
    for i, p in enumerate(periods):
        a, b = num(p["from"]), num(p["to"])
        lv = lvl[i]
        dy = base + lv * step
        tr = mtransforms.offset_copy(ax.transData, fig=fig, x=0, y=dy, units="points")
        leg = 3.0 * fig.dpi / 72 / (ax.transData.transform((0, 1))[1] - ax.transData.transform((0, 0))[1])
        ax.plot(
            [a, a, b, b],
            [-leg, 0, 0, -leg],
            color="black",
            lw=STYLE["lw_thin"],
            zorder=3,
            transform=tr,
            clip_on=False,
        )
        ax.annotate(
            p["label"],
            ((a + b) / 2, 0),
            xytext=(0, dy + 1.5),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=STYLE["font_pt"],
            annotation_clip=False,
        )


# ---------------------------------------------------------------------------
# type: map (지도) — Natural Earth(퍼블릭 도메인) 해안선·국경 사용
# ---------------------------------------------------------------------------
ASSETS = Path(__file__).resolve().parent.parent / "assets"
_MAP_CACHE = {}
MAP_PRESETS = {
    "world": dict(extent=[-170, 180, -58, 78], detail="110m"),
    "east_asia": dict(extent=[95, 150, 15, 52], detail="50m"),
    "korea": dict(extent=[124.3, 131.2, 33.0, 38.9], detail="korea"),
    "korean_peninsula": dict(extent=[123.5, 131.5, 33.0, 43.2], detail="korea"),
    "europe": dict(extent=[-12, 42, 34, 71], detail="50m"),
    "africa": dict(extent=[-20, 55, -36, 38], detail="50m"),
    "americas": dict(extent=[-170, -30, -57, 75], detail="110m"),
    "southeast_asia": dict(extent=[90, 145, -12, 25], detail="50m"),
    "middle_east": dict(extent=[25, 65, 10, 45], detail="50m"),
}


def _load(name):
    if name not in _MAP_CACHE:
        _MAP_CACHE[name] = json.loads((ASSETS / name).read_text(encoding="utf-8"))
    return _MAP_CACHE[name]


def render_map(ax, spec):
    """preset(world|east_asia|korea|korean_peninsula|europe|africa|americas|southeast_asia|middle_east) 또는 extent=[경도0,경도1,위도0,위도1].
    land('light'|'white'|'gray'), borders(국경선), provinces(우리나라 시·도 경계, korea 계열 기본 true),
    highlight=[{country:'ISO3 또는 한글 국가명'|province:'경기', fill, hatch}], graticule={lat:[0], lon:[], labels:true},
    points=[{lon,lat,label,pos,fill,marker}], routes=[{points:[[lon,lat],..], style, arrow}],
    texts=[{lon,lat,text,size}], callouts=[{lon,lat,box:[lon,lat],text}], areas=[{points:[[lon,lat],..], fill, hatch}],
    scale_km(축척 막대 길이), frame(테두리, 기본 true)"""
    if "preset" in spec and spec["preset"] not in MAP_PRESETS:
        raise SpecError(f"map: 알 수 없는 preset {spec['preset']!r}{_suggest(spec['preset'], MAP_PRESETS)}")
    pre = MAP_PRESETS.get(spec.get("preset", ""), {})
    lon0, lon1, lat0, lat1 = spec.get("extent", pre.get("extent", [-170, 180, -58, 78]))
    detail = spec.get("detail", pre.get("detail", "110m" if lon1 - lon0 > 120 else "50m"))
    k = 1.0 if lon1 - lon0 > 120 else math.cos(math.radians((lat0 + lat1) / 2))

    def P(lon, lat):
        return (lon * k, lat)

    ax.set_xlim(lon0 * k, lon1 * k)
    ax.set_ylim(lat0, lat1)
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_visible(spec.get("frame", True))
        sp.set_linewidth(STYLE["lw_thin"])
    ax._sfig_inside = True
    land = fill_color(spec.get("land", "light"))
    bcol = "white" if spec.get("land", "light") in ("light", "gray") else "0.4"
    aliases = {"France": "FRA", "Norway": "NOR"}

    def names(c):
        return {c["name"], c["ko"], aliases.get(c["name"], c["iso"])} - {"-99", "", None}

    def index(res):
        return {key: c for c in _load("world_" + res + ".json") for key in names(c)}

    selected = index("110m" if detail == "110m" else "50m")
    highlights = spec.get("highlight", [])
    if (
        detail == "110m"
        and "detail" not in spec
        and any("country" in h and h["country"] not in selected for h in highlights)
    ):
        detail = "50m"
        selected = index(detail)
    provs = {pv["ko"]: pv for pv in _load("korea_admin1.json")}
    hl = {}
    for h in highlights:
        is_prov = "province" in h
        key = h.get("province") if is_prov else h.get("country")
        pool = provs if is_prov else selected
        require(
            key in pool,
            f"map highlight: {key!r}를 {detail}에서 찾을 수 없음"
            + (_suggest(key, pool) if key not in pool else ""),
        )
        require(not is_prov or detail == "korea", "map highlight: province는 korea 지도가 필요합니다.")
        data = pool[key]
        identifier = data["ko" if is_prov else "name"]
        require(identifier not in hl, f"map highlight: {key!r} 중복")
        hl[identifier] = h
        if not any(
            max(x for x, y in r) >= lon0
            and min(x for x, y in r) <= lon1
            and max(y for x, y in r) >= lat0
            and min(y for x, y in r) <= lat1
            for r in data["rings"]
        ):
            ax.__dict__.setdefault("_sfig_warns", []).append(f"지도 강조 {key!r}가 범위 밖입니다.")

    def draw_ring(ring, fc, ec, lw, hatch=None, z=1, gid="bg"):
        if (
            all(x < lon0 for x, y in ring)
            or all(x > lon1 for x, y in ring)
            or all(y < lat0 for x, y in ring)
            or all(y > lat1 for x, y in ring)
        ):
            return
        pts = [P(x, y) for x, y in ring]
        ax.add_patch(
            Polygon(
                pts,
                closed=True,
                facecolor=fc,
                edgecolor=ec,
                lw=lw,
                hatch=hatch,
                zorder=z,
                joinstyle="round",
                gid=gid,
            )
        )

    korea_mode = detail == "korea"
    world = _load("world_50m.json" if detail in ("50m", "korea") else "world_110m.json")
    for c in world:
        if korea_mode and c["iso"] in ("KOR", "PRK"):
            continue
        h = hl.get(c["name"])
        fc = fill_color(h.get("fill", "gray")) if h else land
        for ring in c["rings"]:
            draw_ring(
                ring,
                fc,
                bcol if spec.get("borders", True) else fc,
                STYLE["lw_thin"] * 0.7,
                h.get("hatch") if h else None,
            )
        if h:
            for ring in c["rings"]:
                draw_ring(ring, "none", "black", STYLE["lw_thin"] * 0.9, z=2)
    if korea_mode:
        out = _load("korea_outline.json")
        for ring in out["PRK"]:
            north = hl.get(selected["PRK"]["name"])
            draw_ring(
                ring,
                fill_color(north.get("fill", "gray")) if north else land,
                bcol,
                STYLE["lw_thin"] * 0.7,
                north.get("hatch") if north else None,
            )
        prov = _load("korea_admin1.json")
        for pv in prov:
            h = hl.get(pv["ko"]) or hl.get(selected["KOR"]["name"])
            fc = fill_color(h.get("fill", "gray")) if h else fill_color(spec.get("korea_fill", "white"))
            for ring in pv["rings"]:
                draw_ring(
                    ring,
                    fc,
                    "0.35" if spec.get("provinces", True) else fc,
                    STYLE["lw_thin"] * 0.6,
                    h.get("hatch") if h else None,
                    z=2,
                )
        for ring in out["KOR"]:
            draw_ring(ring, "none", "black", STYLE["lw_thin"] * 1.1, z=3)
    g = spec.get("graticule", {"lat": [0] if lat0 < 0 < lat1 else [], "labels": True})
    for la in g.get("lat", []):
        ax.plot(
            [lon0 * k, lon1 * k],
            [la, la],
            color="black",
            lw=STYLE["lw_thin"] * 0.8,
            ls=STYLE["dash"],
            zorder=4,
            gid="bg",
        )
        if g.get("labels", True):
            ax.annotate(
                f"{abs(la):g}°" + ("" if la == 0 else ("N" if la > 0 else "S")),
                (lon0 * k, la),
                xytext=(2, 1),
                textcoords="offset points",
                ha="left",
                va="bottom",
                fontsize=STYLE["small_pt"] - 1.5,
                zorder=6,
            )
    for lo in g.get("lon", []):
        ax.plot(
            [lo * k, lo * k],
            [lat0, lat1],
            color="black",
            lw=STYLE["lw_thin"] * 0.8,
            ls=STYLE["dash"],
            zorder=4,
            gid="bg",
        )
        if g.get("labels", True):
            ax.annotate(
                f"{abs(lo):g}°" + ("E" if lo > 0 else "W" if lo < 0 else ""),
                (lo * k, lat0),
                xytext=(1, 1),
                textcoords="offset points",
                ha="left",
                va="bottom",
                fontsize=STYLE["small_pt"] - 1.5,
                zorder=6,
            )
    for a in spec.get("areas", []):
        draw_ring(
            a["points"],
            fill_color(a.get("fill", "gray")),
            "black",
            STYLE["lw_thin"],
            a.get("hatch"),
            z=4,
            gid=None,
        )
    for r in spec.get("routes", []):
        pts = [P(*q) for q in r["points"]]
        ax.plot(
            *zip(*pts),
            color="black",
            lw=STYLE["lw_curve"] * 0.8,
            ls=STYLE["dash"] if r.get("style") == "dashed" else "-",
            zorder=6,
        )
        if r.get("arrow", True):
            arrow(ax, pts[-2], pts[-1], lw=0.01, head=4.5, zorder=7)
    for p in spec.get("points", []):
        if not (lon0 <= p["lon"] <= lon1 and lat0 <= p["lat"] <= lat1):
            ax.__dict__.setdefault("_sfig_warns", []).append(
                f"지도 지점 {p.get('label', '')!r}이 표시 범위 밖입니다."
            )
            continue
        q = P(p["lon"], p["lat"])
        ax.plot(
            [q[0]],
            [q[1]],
            ls="none",
            marker=p.get("marker", "o"),
            ms=p.get("size", 2.8),
            mfc=fill_color(p.get("fill", "black")),
            mec="black",
            mew=0.6,
            zorder=8,
        )
        if p.get("label"):
            put_text(
                ax,
                q,
                p["label"],
                p.get("pos", "auto"),
                off=p.get("off", 2.5),
                path_effects=[patheffects.withStroke(linewidth=2.2, foreground="white")],
            )
    for t in spec.get("texts", []):
        ax.text(
            *P(t["lon"], t["lat"]),
            t["text"],
            ha="center",
            va="center",
            fontsize=t.get("size", STYLE["small_pt"]),
            zorder=7,
            gid="inner",
        )
    for c in spec.get("callouts", []):
        k_callout(
            ax,
            {
                "at": list(P(c["lon"], c["lat"])),
                "box": list(P(*c["box"])),
                "text": c["text"],
                "size": c.get("size"),
            },
            None,
            None,
        )
    if spec.get("scale_km"):
        km = spec["scale_km"]
        deg = km / (111.32 * math.cos(math.radians((lat0 + lat1) / 2)))
        x1 = lon1 * k - (lon1 - lon0) * k * 0.06
        y = lat0 + (lat1 - lat0) * 0.05
        ax.plot([x1 - deg * k, x1], [y, y], color="black", lw=STYLE["lw_curve"], zorder=9, solid_capstyle="butt")
        for xx in (x1 - deg * k, x1):
            ax.plot([xx, xx], [y, y + (lat1 - lat0) * 0.012], color="black", lw=STYLE["lw_thin"], zorder=9)
        ax.annotate(
            f"{km:g} km",
            (x1 - deg * k / 2, y),
            xytext=(0, 2),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=STYLE["small_pt"] - 1.5,
            zorder=9,
            gid="inner",
        )


def _map_size(spec, w):
    pre = MAP_PRESETS.get(spec.get("preset", ""), {})
    lon0, lon1, lat0, lat1 = spec.get("extent", pre.get("extent", [-170, 180, -58, 78]))
    k = 1.0 if lon1 - lon0 > 120 else math.cos(math.radians((lat0 + lat1) / 2))
    return w, w * (lat1 - lat0) / ((lon1 - lon0) * k)


# ---------------------------------------------------------------------------
# 진입점
# ---------------------------------------------------------------------------
RENDER = {
    "graph": render_graph,
    "solid": render_solid,
    "chart": render_chart,
    "table": render_table,
    "pedigree": render_pedigree,
    "ternary": render_ternary,
    "timeline": render_timeline,
    "map": render_map,
}


def _size(spec, default_w=60):
    w = spec.get("width_mm", default_w) * MM
    if "height_mm" in spec:
        return w, spec["height_mm"] * MM
    if spec.get("type") == "graph" and spec.get("aspect", "equal") == "equal":
        xl, yl = spec.get("xlim", [-5, 5]), spec.get("ylim", [-5, 5])
        return w, w * (num(yl[1]) - num(yl[0])) / (num(xl[1]) - num(xl[0]))
    if spec.get("type") == "map" and "height_mm" not in spec:
        return _map_size(spec, w)
    if spec.get("type") == "ternary" and "height_mm" not in spec:
        return w, w * 0.95
    if spec.get("type") == "timeline" and "height_mm" not in spec:
        return w, spec.get("height_mm", 22) * MM
    if spec.get("type") == "chart" and spec.get("kind") == "pie" and "height_mm" not in spec:
        return w, w * (0.75 if spec.get("legend_items") else 1.0)
    if spec.get("type") == "pedigree" and "height_mm" not in spec:
        ind = spec["individuals"]
        xs = [num(v["x"]) for v in ind.values()]
        gens = [num(v["gen"]) for v in ind.values()]
        span_x = max(xs) - min(xs) + 2 + (4 if spec.get("legend") else 0)
        span_y = (max(gens) - min(gens)) * spec.get("gen_gap", 3.0) + 2
        return w, w * span_y / span_x
    if spec.get("type") == "table":
        rows, nc = _table_grid(spec)
        units = sum(spec.get("col_widths") or _auto_widths(spec))
        if "width_mm" not in spec:  # 글자 크기(약 3.2mm/단위)에 맞춰 자동 폭
            w = units * 3.2 * MM
        return w, len(rows) * spec.get("row_mm", 6) * MM
    return w, w * 0.7


def _canvas(w, h):
    require(
        all(math.isfinite(v) and 0 < v <= 420 * MM + 1e-9 for v in (w, h)) and w * h * 300**2 <= 24_000_000,
        "그림 크기 또는 종횡비가 너무 큽니다.",
    )
    return plt.figure(figsize=(w, h), dpi=300)


def build_figure(spec):
    for s_ in spec["panels"] if spec.get("type") == "panels" else [spec]:
        if s_.get("type") not in RENDER:
            raise SpecError(
                f"알 수 없는 type {s_.get('type')!r}{_suggest(s_.get('type'), list(RENDER) + ['panels'])}"
            )
    setup_style(sans=spec.get("sans", False), english=spec.get("lang") == "en")
    if spec.get("type") == "panels":
        subs = spec["panels"]
        sizes = [_size(s) for s in subs]
        cap_h = 6 * MM
        gap = spec.get("gap_mm", 6) * MM
        W = sum(s[0] for s in sizes) + gap * (len(subs) - 1)
        H = max(s[1] for s in sizes) + cap_h
        fig = _canvas(W, H)
        x0 = 0
        caps = spec.get("captions", [f"({c})" for c in "가나다라마바사아"])
        for i, (s, (w, h)) in enumerate(zip(subs, sizes)):
            ax = fig.add_axes([x0 / W, cap_h / H, w / W, h / H])  # 아래 맞춤
            RENDER[s["type"]](
                ax, dict(s, legend=False) if spec.get("shared_legend") and s["type"] == "chart" else s
            )
            ax._sfig_cap = caps[i]
            x0 += w + gap
        axes_list = [a for a in fig.axes if hasattr(a, "_sfig_cap")]
        for a in axes_list:
            bb = a.get_position()
            fig.text((bb.x0 + bb.x1) / 2, 0, a._sfig_cap, ha="center", va="top")
    else:
        w, h = _size(spec)
        fig = _canvas(w, h)
        if spec["type"] == "chart" and spec.get("kind") == "pie":
            ax = fig.add_axes([0.05, 0.05, 0.6 if spec.get("legend_items") else 0.9, 0.85])
        elif spec["type"] == "chart":
            ax = fig.add_axes([0.15, 0.16, 0.8, 0.7 if spec.get("title") else 0.78])
        elif spec["type"] == "map":
            ax = fig.add_axes([0.0, 0.0, 1.0, 1.0])
        else:
            ax = fig.add_axes([0.06, 0.06, 0.88, 0.88])
        RENDER[spec["type"]](ax, spec)
    resolve_auto_labels(fig)
    if spec["type"] == "panels":
        # 자동 라벨과 이중 축 눈금까지 배치한 뒤 캡션, 공통 범례, 출처 순서로 쌓는다.
        fig.canvas.draw()
        r = fig.canvas.get_renderer()
        u = fig.dpi / 72
        y = min(ax.get_tightbbox(r).y0 for ax in fig.axes) - 3 * u
        for text in fig.texts:
            text.set_y(y / fig.bbox.height)
        y = min(t.get_window_extent(r).y0 for t in fig.texts) - 4 * u
        if spec.get("shared_legend"):
            from matplotlib.lines import Line2D

            handles = []
            for i, item in enumerate(spec["shared_legend"]):
                fc, hatch = _series_style(i, item)
                if item.get("kind") == "line":
                    handle = Line2D(
                        [],
                        [],
                        marker=item.get("marker", "o"),
                        ms=3,
                        color="black",
                        lw=STYLE["lw_curve"],
                        label=item["name"],
                    )
                else:
                    handle = Rectangle(
                        (0, 0), 1, 1, facecolor=fc, hatch=hatch, edgecolor="black", lw=0.5, label=item["name"]
                    )
                handles.append(handle)
            legend = fig.legend(
                handles=handles,
                loc="upper center",
                bbox_to_anchor=(0.5, y / fig.bbox.height),
                borderaxespad=0,
                fontsize=STYLE["small_pt"],
                ncol=spec.get("legend_ncol", len(handles)),
                frameon=False,
            )
            y = legend.get_window_extent(r).y0 - 4 * u
        if spec.get("source"):
            fig.text(
                0.99, y / fig.bbox.height, spec["source"], ha="right", va="top", fontsize=STYLE["small_pt"] - 1
            )
    return fig


def _export(fig, spec, out, dpi):
    """글자·캡션까지 포함하여 균등 축소/확대하고 필요한 만큼 사방에 흰 여백을 둔다."""
    fig.canvas.draw()
    box = fig.get_tightbbox(fig.canvas.get_renderer()).padded(0.045)
    w = spec.get("width_mm", fig.get_figwidth() / MM) * MM
    h = spec.get("height_mm", 0) * MM or w * box.height / box.width
    require(all(0 < v <= 420 * MM + 1e-8 for v in (w, h)), "출력 크기 또는 종횡비가 너무 큽니다.")
    px, py = round(w * dpi), round(h * dpi)
    require(min(px, py) > 0 and px * py <= 24_000_000, "출력 해상도는 2400만 화소 이내로 지정하세요.")
    # 같은 viewBox와 같은 배율을 사용한다. PNG의 정수 픽셀 반올림만 양쪽에 분배한다.
    scale = min(w / box.width, h / box.height)
    render_dpi = dpi * scale
    require(
        0.1 <= render_dpi <= 4800 and fig.get_figwidth() * fig.get_figheight() * render_dpi**2 <= 65e6,
        "출력 배율을 조정하세요.",
    )

    def centered(width, height):
        return mtransforms.Bbox.from_bounds(
            box.x0 + (box.width - width) / 2, box.y0 + (box.height - height) / 2, width, height
        )

    buf = io.BytesIO()
    fig.savefig(
        buf,
        dpi=render_dpi,
        format="png",
        bbox_inches=centered((px + 0.01) / render_dpi, (py + 0.01) / render_dpi),
        facecolor="white",
    )
    buf.seek(0)
    png = io.BytesIO()
    with Image.open(buf) as im:
        require(im.size == (px, py), f"PNG 크기 불일치 {im.size}, 예상 {(px, py)}")
        im.save(png, format="PNG", dpi=(dpi, dpi))
    files = {out.with_suffix(".png") if out.suffix.lower() == ".svg" else out: png.getvalue()}
    if out.suffix.lower() == ".svg":
        for artist in fig.findobj():
            if artist.get_gid() in ("inner", "bg", "chk"):
                artist.set_gid(None)
        vector = io.BytesIO()
        fig.savefig(
            vector,
            format="svg",
            bbox_inches=centered(w / scale, h / scale),
            facecolor="white",
            metadata={"Date": None},
        )
        data = vector.getvalue().decode("utf8")
        data, n = re.subn(
            r'width="[\d.]+pt" height="[\d.]+pt"', f'width="{w * 72:.8f}pt" height="{h * 72:.8f}pt"', data, count=1
        )
        require(n == 1, "SVG 크기를 확인할 수 없습니다.")
        files[out] = data.encode("utf8")
    return files


def _commit(files):
    # 계산이나 인코딩 실패 시 기존 파일을 보존한다.
    staged = {}
    try:
        for dst, data in files.items():
            dst.parent.mkdir(parents=True, exist_ok=True)
            require(not dst.is_dir(), f"파일 대신 폴더가 지정되었습니다. {dst}")
            with tempfile.NamedTemporaryFile(dir=dst.parent, delete=False) as tmp:
                staged[dst] = Path(tmp.name)
                tmp.write(data)
        for dst, src in staged.items():
            src.replace(dst)
    finally:
        for src in staged.values():
            src.unlink(missing_ok=True)


def render(spec: dict, out: str, dpi: int = 300, check: bool = True, *, strict: bool = False):
    out = Path(out)
    require(out.suffix.lower() in (".svg", ".png"), "출력 파일은 .svg 또는 .png로 지정하세요.")
    require(type(dpi) is int and 72 <= dpi <= 1200, "dpi는 72~1200 정수입니다.")
    spec = validate(spec)
    existing = set(plt.get_fignums())
    with (
        matplotlib.rc_context({"text.usetex": False, "svg.hashsalt": "suneung-figure", "axes.grid": False}),
        warnings.catch_warnings(record=True) as caught,
    ):
        warnings.simplefilter("always")
        try:
            fig = build_figure(spec)
            warns = check_layout(fig) if check else []
            if strict and warns:
                return out, warns
            files = _export(fig, spec, out, dpi)
            for record in caught:
                msg = str(record.message)
                if "Glyph" in msg and "missing" in msg:
                    warns.append("글꼴에 없는 문자 " + msg.split(" missing")[0])
                elif issubclass(record.category, (RuntimeWarning, UserWarning)):
                    warns.append(msg)
            warns = sorted(set(warns))
            if not (strict and warns):
                _commit(files)
            return out, warns
        finally:
            for idx in set(plt.get_fignums()) - existing:
                plt.close(idx)


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    try:
        opts = list(argv[3:])
        dpi = 300
        if "--dpi" in opts:
            idx = opts.index("--dpi")
            require(idx + 1 < len(opts) and opts[idx + 1].isdigit(), "--dpi 뒤에 정수 해상도를 넣으세요.")
            dpi = int(opts[idx + 1])
            del opts[idx : idx + 2]
        for opt in opts:
            require(opt in ("--debug", "--strict"), f"알 수 없는 옵션 {opt}")
        path = Path(argv[1])
        require(path.is_file() and path.stat().st_size <= 1024 * 1024, "1 MiB 이하의 명세 파일이 필요합니다.")
        spec = json.loads(path.read_text(encoding="utf-8-sig"))
        strict = "--strict" in opts
        out, warns = render(spec, argv[2], dpi, strict=strict)
        for w in warns:
            print("WARN", w, file=sys.stderr)
        if strict and warns:
            return 3
        print(out)
        return 0
    except Exception as e:
        if "--debug" in argv:
            raise
        if isinstance(e, json.JSONDecodeError):
            msg = f"JSON 문법 오류 {e.lineno}행 {e.colno}열 — {e.msg}"
        elif isinstance(e, KeyError):
            msg = f"필수 키 {e.args[0]!r}가 없음 → references/spec.md 확인"
        elif isinstance(e, (ValueError, OSError)):
            msg = str(e)
        else:
            msg = f"명세의 자료형·구조 및 값 확인 → {e}"
        print("ERROR", " ".join(msg.split())[:400], file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
