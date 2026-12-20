"""화면 좌표에서 최종 배치 검사. 자동 배치와 사후 검수가 같은 장애물을 사용한다."""

import numpy as np
from matplotlib.patches import FancyArrowPatch
from matplotlib.path import Path
from matplotlib.transforms import Bbox


def _texts(ax):
    items = list(ax.texts)
    if ax.axison:
        items.extend([ax.title])
        for axis in (ax.xaxis, ax.yaxis):
            if not axis.get_visible():
                continue
            items.extend([axis.label, axis.get_offset_text()])
            lo, hi = sorted(axis.get_view_interval())
            for tick in axis.get_major_ticks():
                if lo - 1e-8 <= tick.get_loc() <= hi + 1e-8:
                    items.extend([tick.label1, tick.label2])
    return [t for t in items if t.get_visible() and t.get_text().strip()]


def _ax_paths(ax):
    paths = []

    def add(kind, path, artist):
        clip = artist.get_clip_box() if artist.get_clip_on() else None
        if isinstance(path, Bbox) or (path.codes is None and np.isfinite(path.vertices).all()):
            paths.append((kind, path, clip))
            return
        # CLOSEPOLY의 더미 좌표가 원점으로 이어지거나 끊어진 곡선이 연결되지 않게 분리한다.
        vertices = []
        for coord, code in path.iter_segments(curves=False, remove_nans=True, simplify=False):
            if code == Path.MOVETO:
                if len(vertices) > 1:
                    paths.append((kind, Path(vertices), clip))
                vertices = [coord]
            elif code == Path.CLOSEPOLY:
                if vertices:
                    vertices.append(vertices[0])
            else:
                vertices.append(coord)
        if len(vertices) > 1:
            paths.append((kind, Path(vertices), clip))

    for ln in ax.lines:
        if ln.get_gid() == "bg" or not ln.get_visible():
            continue
        path = ln.get_transform().transform_path(ln.get_path())
        if ln.get_linestyle() not in ("None", "none", "", " ") and ln.get_linewidth() > 0 and len(path) > 1:
            add("선", path, ln)
        if ln.get_marker() not in (None, "None", "none", "", " "):
            radius = (ln.get_markersize() + ln.get_markeredgewidth()) * ax.figure.dpi / 144
            for x, y in path.vertices:
                if np.isfinite([x, y]).all():
                    add("점", Bbox.from_extents(x - radius, y - radius, x + radius, y + radius), ln)
    for p in [*ax.patches, *(ax.spines.values() if ax.axison else [])]:
        if p.get_gid() == "bg" or not p.get_visible() or p.get_linewidth() <= 0:
            continue
        kind = "화살표" if isinstance(p, FancyArrowPatch) else "도형"
        add(kind, p.get_transform().transform_path(p.get_path()), p)
    for col in ax.collections:
        if col.get_gid() == "bg" or not col.get_visible():
            continue
        for path in col.get_paths():
            add("곡선", col.get_transform().transform_path(path), col)
    return paths


def _hit(bounds, paths):
    for kind, path, clip in paths:
        box = Bbox.intersection(bounds, clip) if clip is not None else bounds
        if box is None:
            continue
        if isinstance(path, Bbox):
            if box.overlaps(path):
                return kind
        elif path.intersects_bbox(box, filled=False):
            return kind
    return None


def _outside(ax, b):
    return getattr(ax, "_sfig_inside", False) and not (
        ax.bbox.contains(b.x0, b.y0) and ax.bbox.contains(b.x1, b.y1)
    )


def _collides(ax, t, r, paths):
    b = t.get_window_extent(r)
    if _outside(ax, b) or _hit(b.expanded(0.99, 0.92), paths):
        return True
    if ax.get_legend() and b.overlaps(ax.get_legend().get_window_extent(r)):
        return True
    return any(o is not t and b.overlaps(o.get_window_extent(r)) for o in _texts(ax))


def check_layout(fig):
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    warns = []
    labels = []
    legends = []
    for ax in fig.axes:
        warns.extend(getattr(ax, "_sfig_warns", []))
        paths = _ax_paths(ax)
        for t in _texts(ax):
            raw = t.get_window_extent(r)
            if _outside(ax, raw):
                warns.append(f"글자가 지도 범위 밖: {t.get_text()!r}")
            b = raw.expanded(0.92, 0.8)
            # 'inner'는 도형 내부 표기이므로 경계선 검사만 생략한다.
            labels.append((t, b))
            if t.get_gid() == "inner":
                continue
            kind = _hit(b, paths)
            if kind:
                particle = "와" if kind == "화살표" else "과"
                warns.append(f"라벨이 {kind}{particle} 겹침: {t.get_text()!r} → pos/off 조정")
        leg = ax.get_legend()
        if leg and leg.get_visible():
            lb = leg.get_window_extent(r).expanded(0.97, 0.9)
            legends.append((lb, paths))
    labels.extend(
        (t, t.get_window_extent(r).expanded(0.92, 0.8))
        for t in fig.texts
        if t.get_visible() and t.get_text().strip()
    )
    # x 방향 정렬로 멀리 있는 라벨의 비교 생략
    active = []
    for t, b in sorted(labels, key=lambda e: e[1].x0):
        active = [(u, c) for u, c in active if c.x1 >= b.x0]
        for u, c in active:
            if b.overlaps(c):
                warns.append(f"라벨 겹침: {u.get_text()!r} ↔ {t.get_text()!r}")
        active.append((t, b))
    for lb, paths in legends:
        if _hit(lb, paths) or any(lb.overlaps(b) for t, b in labels):
            warns.append("범례가 그래프와 겹침 → legend_loc 또는 legend_anchor 조정")
    return sorted(set(warns))
