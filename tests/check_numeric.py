"""예제 좌표, 그래프 데이터, 도표 수치 대조. 선택적 인수는 결과 CSV 경로다."""

import csv
import json
import math
import sys
from pathlib import Path

import numpy as np

root = Path(__file__).resolve().parents[1]
here = Path(__file__).resolve().parent / "regression"

sys.path.insert(0, str(root / "scripts"))
import sfig as s  # noqa: E402

s.setup_style()
records = []


def read(n):
    if n.startswith("N"):
        p = next((here / "new").glob(n + "*.json"))
    elif n.startswith("P"):
        p = next((here / "probes").glob(n + "*.json"))
    else:
        p = root / ("tests/cases" if n.startswith("ok") else "examples") / (n + ".json")
    return json.loads(p.read_text())


def graph(n):
    a = s.plt.figure().add_subplot()
    try:
        s.render_graph(a, s.validate(read(n)))
    finally:
        s.plt.close(a.figure)
    return a


def chk(n, k, v, target=None, tol=1e-8):
    v = np.asarray(v)
    err = None if target is None else float(np.max(np.abs(v - np.asarray(target))))
    status = "INFO" if target is None else ("PASS" if err <= tol else "CHECK")
    records.append(
        [
            n,
            k,
            status,
            ",".join(f"{z:.11g}" for z in v.ravel()),
            "" if target is None else str(target),
            "" if err is None else err,
            "" if err is None else tol,
        ]
    )


def lines(ax):
    return [l for l in ax.lines if len(l.get_xdata()) > 1]


def points(ax):
    return np.array([l.get_xydata()[0] for l in ax.lines if len(l.get_xdata()) == 1 and l.get_marker() == "o"])


def curve(n, i, f):
    l = lines(graph(n))[i]
    x, y = l.get_xydata().T
    chk(n, "curve residual (finite samples) #" + str(i), np.nanmax(np.abs(y - f(x))), 0, 1e-10)


def main():
    n = "math_area"
    a = graph(n)
    chk(n, "P", points(a)[0], [3, 3])
    curve(n, 0, lambda x: x * (4 - x))
    x, y = a.collections[0].get_paths()[0].vertices.T
    chk(n, "polygon integral", abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1))) / 2, 4.5, 2e-5)
    n = "math_cubic_tangent"
    a = graph(n)
    F = lambda x: (2 * x**3 - 9 * x * x + 9 * x) / 3
    curve(n, 0, F)
    x, y = lines(a)[1].get_xydata().T
    chk(n, "tangent slope", np.diff(y) / np.diff(x), 3)
    chk(n, "tangent intercept", y[0] - 3 * x[0], 0)
    p, q = points(a)
    chk(n, "A", p, [(3 - 3**0.5) / 2, 3**0.5 / 2])
    chk(n, "beta guide", lines(a)[2].get_xdata()[0], (3 + 3**0.5) / 2)
    chk(n, "P and y=-1", [F(q[0]), q[1]], [-1, -1])
    chk(n, "P x", q[0])
    n = "math_exp_log"
    a = graph(n)
    curve(n, 0, lambda x: np.exp(x * math.log(2)) - 1)
    curve(n, 1, lambda x: np.log1p(x) / math.log(2))
    chk(n, "A B C", points(a), [[1, 1], [math.log2(3), 2], [2, math.log2(3)]])
    chk(n, "B,C residual on extra line (not specified as intersections)", points(a)[1:].sum(axis=1) - 3)
    n = "math_trig"
    a = graph(n)
    curve(n, 0, lambda x: 3**0.5 * np.sin(x) - np.cos(x))
    chk(n, "A B", points(a), [[math.pi / 3, 1], [math.pi, 1]])
    chk(n, "peak guide", np.array(lines(a)[2].get_xdata())[0], 2 * math.pi / 3)
    n = "math_ellipse"
    a = graph(n)
    f1, f2, p = points(a)
    chk(n, "focus sum", np.linalg.norm(p - f1) + np.linalg.norm(p - f2), 8)
    x, y = a.collections[0].get_paths()[0].vertices.T
    chk(n, "implicit contour max residual", np.max(abs(x * x / 16 + y * y / 7 - 1)), 0, 1e-5)
    n = "math_piecewise"
    a = graph(n)
    marks = [(tuple(l.get_xydata()[0]), l.get_markerfacecolor()) for l in a.lines if len(l.get_xdata()) == 1]
    for xy, face, exp in [((1, 1), "white", 0), ((1, 1), "black", 1), ((1, 2), "white", 1)]:
        chk(n, str(xy) + " " + face + " marker count assuming f(1)=1", marks.count((xy, face)), exp)
    for i, fn in enumerate([lambda x: -1 - x, lambda x: 1 + x * x / 2, lambda x: x * 2, lambda x: 0.9 * x + 0.1]):
        curve(n, i, fn)
    n = "math_number_line"
    chk(n, "P", points(graph(n))[0], [2, 0])
    n = "geom_triangle"
    d = read(n)["elements"]
    chk(n, "ABCD radii", [math.hypot(*s.pt(p)) for p in [*d[1]["points"], d[3]["at"]]], [3] * 4)
    n = "solid_cube_section"
    d = read(n)
    v = d["vertices"]
    chk(n, "M midpoint", v["M"], np.mean([v["A"], v["D"]], axis=0).tolist())
    chk(n, "AC CF FA lengths", [math.dist(v[k], v[l]) for k, l in ["AC", "CF", "FA"]], [math.sqrt(32)] * 3)
    n = "solid_sphere_plane"
    d = read(n)
    r = s.num(d["ellipses"][0]["r"])
    h = math.dist(d["vertices"]["O"], d["vertices"]["H"])
    chk(n, "section radius", r, math.sqrt(1.41))
    chk(n, "sphere identity", r * r + h * h, d["spheres"][0]["r"] ** 2)
    n = "phys_refraction"
    d = read(n)["elements"]
    arr = np.array(d[3]["points"])
    chk(n, "interface heights", arr[1:3, 1], d[0]["bounds"][1:3])
    dx, dy = np.diff(arr, axis=0).T
    chk(n, "angle to normal (deg)", np.degrees(np.arctan2(abs(dx), abs(dy))))
    n = "phys_collision_panels"
    d = read(n)["panels"][1]["elements"]
    levels = [d[k]["at"][1] for k in range(1, 4)]
    chk(n, "levels relative to v from zero", np.array(levels) / levels[2], [3, 2, 1])
    chk(
        n,
        "duration of first slowing vs dim",
        d[0]["points"][2][0] - d[0]["points"][1][0],
        d[6]["to"][0] - d[6]["from"][0],
    )
    n = "phys_incline_pulley"
    d = read(n)["elements"]
    t = math.radians(d[1]["angle"])
    c = np.array(d[4]["center"])
    chk(n, "A normal clearance", c @ [-math.sin(t), math.cos(t)] - d[4]["h"] / 2, 0, 1e-4)
    chk(
        n,
        "spring to A gap",
        math.dist(d[3]["to"], c - d[4]["w"] / 2 * np.array([math.cos(t), math.sin(t)])),
        0,
        1e-4,
    )
    for i, p in [(5, "to"), (8, "from")]:
        a, b = np.array(d[i][p]), np.array(d[7]["center"])
        u = np.array(d[i]["to"]) - d[i]["from"]
        chk(n, "rope tangent r " + str(i), np.linalg.norm(a - b), d[7]["r"], 1e-4)
        chk(n, "rope tangent dot " + str(i), (a - b) @ (u / np.linalg.norm(u)), 0, 1e-4)
    chk(n, "ground ends before vertical rope", int(d[0]["to"][0] < d[8]["from"][0]), 1)
    n = "phys_magnetic_field"
    d = read(n)["elements"]
    chk(
        n, "I and II borders", [d[0]["at"][0], d[1]["at"][0], d[1]["at"][0] + d[1]["w"]], [i["at"] for i in d[-3:]]
    )
    chk(n, "point p on loop right edge", d[3]["at"][0], d[2]["points"][1][0])
    n = "phys_circuit"
    d = read(n)["elements"]
    chk(n, "wire ends at meter terminals", [d[8]["points"][-1], d[10]["points"][0]], [d[9]["to"], d[9]["from"]])
    n = "ok_math_circle_line"
    p = points(graph(n))
    chk(
        n,
        "circle and line max residual",
        max(abs((p**2).sum(axis=1) - 4).max(), abs(p[:, 1] - p[:, 0] - 1).max()),
        0,
    )
    n = "ok_phys_projectile"
    p = points(graph(n))
    chk(n, "flight max residual", max(abs(p[:, 1] - (2.5 - 0.156 * p[:, 0] ** 2))), 0)
    chk(n, "R vertical position", p[-1, 1])
    n = "soc_population_pyramid"
    d = read(n)
    chk(
        n,
        "all ages both sexes (%) 1990 and 2020",
        [sum(d[i + "male"]) + sum(d[i + "female"]) for i in ["compare_", ""]],
        [100, 100],
        1e-9,
    )
    n = "soc_stacked_mobility"
    chk(n, "stack totals", np.sum([j["values"] for j in read(n)["series"]], axis=0), [100, 100])
    n = "soc_pie_energy"
    chk(n, "total", sum(read(n)["values"]), 100)
    n = "soc_ternary_industry"
    chk(n, "point totals", [p["a"] + p["b"] + p["c"] for p in read(n)["points"]], [100] * 4)
    n = "bio_sarcomere"
    d = read(n)["elements"][0]
    chk(n, "H width", d["bracket"][1][1] - d["bracket"][1][0], d["L"] - 2 * d["actin"])
    n = "chem_atom_models"
    chk(n, "shell totals", [sum(i["shells"]) for i in read(n)["elements"]], [8, 11])
    chk("N1", "P Q", points(graph("N1")), [[2, 2], [-1.5, 0.25]])
    curve("N2", 0, lambda x: 2 * np.cos(np.pi * x / 2))
    chk("N3", "stack totals", np.sum([j["values"] for j in read("N3")["series"]], axis=0), [100, 100, 100])
    for code in ["P01", "P02", "P29"]:
        try:
            a = graph(code)
        except s.SpecError as e:
            chk(
                code,
                "reject undefined tangent or false root",
                int(("접선" if code == "P01" else "교점") in str(e)),
                1,
            )
        else:
            chk(code, "invalid result accepted", 0, 1)
    for name in ["bar_bar_width-a", "bar_bar_width-b", "bar_grid-b"]:
        a = s.plt.figure().add_subplot()
        spec = json.loads((here / "options" / (name + ".json")).read_text())
        s.render_chart(a, spec)
        bars = a.patches
        w = bars[0].get_width()
        chk(name, "first group centre", np.mean([bars[i].get_x() + w / 2 for i in [0, 3]]), 0)
        chk(name, "gap between adjacent bars", bars[3].get_x() - bars[0].get_x() - w, 0)
        if name == "bar_grid-b":
            chk(
                name,
                "grid x/y visible",
                [int(any(l.get_visible() for l in ls)) for ls in [a.get_xgridlines(), a.get_ygridlines()]],
                [1, 0],
            )
        s.plt.close(a.figure)

    chk(
        "P03",
        "double root outside grid",
        s.resolve_point({"intersect": ["(x-0.27182)**2", "0"], "bracket": [-1, 1]}),
        [0.27182, 0],
    )
    for form in ("(x-1)**2+0.01", "1/(x-.213)", "x**2-1"):
        try:
            s.resolve_point({"intersect": [form, "0"], "bracket": [-2, 2]})
        except s.SpecError:
            chk(form, "invalid bracket rejected", 1, 1)
        else:
            chk(form, "invalid bracket accepted", 0, 1)
    variant = read("math_area")
    variant["functions"]["f"] = "-x**2+3*x"
    variant = s.validate(variant)["elements"]
    chk(
        "references",
        "recomputed P, guide and shading",
        [*variant[3]["at"], *variant[4]["at"], variant[0]["domain"][1]],
        [2, 2, 2, 2, 2],
    )
    chk("references", "recomputed label", int(variant[4]["xlabel"] == "$2$"), 1)
    for quality in ["a", "b"]:
        chart = json.loads((here / "options" / ("pie_donut-" + quality + ".json")).read_text())
        a = s.plt.figure().add_subplot()
        s.render_chart(a, chart)
        chk("pie_donut-" + quality, "actual inner radius", 1 - a.patches[0].width, chart["donut"])
        s.plt.close(a.figure)
    for name in [
        "bar_fill",
        "bar_hatch",
        "bar_legend",
        "bar_legend_anchor",
        "bar_source_off",
        "bar_xlim",
        "bar_xticks",
        "bar_xunit",
        "line_marker",
        "ternary_off",
    ]:
        spec = json.loads((here / "options" / (name + "-b.json")).read_text())
        fig = s.build_figure(s.validate(spec))
        ax = fig.axes[0]
        try:
            if name == "bar_fill":
                chk(name, "bar RGB", ax.patches[0].get_facecolor()[:3], [0, 0, 0])
            if name == "bar_hatch":
                chk(name, "hatch", int(ax.patches[0].get_hatch() == "////"), 1)
            if name == "bar_legend":
                chk(name, "legend hidden", int(ax.get_legend() is None), 1)
            if name == "bar_legend_anchor":
                loc = ax.get_legend().get_bbox_to_anchor().get_points()[0]
                chk(name, "legend anchor", ax.transAxes.inverted().transform(loc), [0.5, 1.3])
            if name == "bar_source_off":
                chk(name, "source annotation offset", ax.texts[-1].get_position(), [0, -40])
            if name == "bar_xlim":
                chk(name, "x limits", ax.get_xlim(), [-1, 6])
            if name == "bar_xticks":
                chk(name, "tick locations", ax.get_xticks(), [0, 2])
                chk(name, "tick names", int([t.get_text() for t in ax.get_xticklabels()] == ["갑국", "병국"]), 1)
            if name == "bar_xunit":
                chk(name, "unit", int(ax.texts[-1].get_text() == "(연도)"), 1)
            if name == "line_marker":
                chk(name, "marker", int(ax.lines[0].get_marker() == "^"), 1)
            if name == "ternary_off":
                chk(name, "label offset", ax.texts[-1].get_position(), [0, 9])
        finally:
            s.plt.close(fig)
    a = graph("P32")
    chk("P32", "isolated point and open limit", points(a), [[0, 0], [0, 1]])
    bad_scaled = ["where(x<0,-1e-12,1e-12)", "1e-15*(x**2+.1)"]
    for form in bad_scaled:
        try:
            s.resolve_point({"intersect": [form, "0"], "bracket": [-1, 1]})
        except s.SpecError:
            chk(form, "no false root near zero", 1, 1)
        else:
            chk(form, "non-root accepted", 0, 1)
    if len(sys.argv) > 1:
        with Path(sys.argv[1]).open("w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["id", "measurement", "result", "observed", "expected", "max_abs_error", "tolerance"])
            w.writerows(records)
    checks = [r for r in records if r[2] != "INFO"]
    fails = [r for r in checks if r[2] != "PASS"]
    for row in fails:
        print("FAIL", *row)
    print(f"수치 검산 {len(checks) - len(fails)}/{len(checks)} 통과, 참고 측정 {len(records) - len(checks)}건")
    return int(bool(fails))


if __name__ == "__main__":
    sys.exit(main())
