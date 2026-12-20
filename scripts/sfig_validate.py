"""입력 정규화와 그림 종류별 사전 검증. 호출자의 JSON 객체는 변경하지 않는다."""

import copy
import math
import re

if __package__:
    from .sfig_math import SpecError, _compile, num, pt, resolve_point
else:
    from sfig_math import SpecError, _compile, num, pt, resolve_point


def require(test, msg):
    if not test:
        raise SpecError(msg)


def limits(value, depth=0):
    require(depth <= 24, "JSON 중첩 한도를 넘었습니다.")
    if isinstance(value, dict):
        for k in ("font_pt", "size", "lw", "head"):
            if k in value and type(value[k]) in (float, int):
                require((0 if k == "lw" else 0.001) <= value[k] <= 128, f"{k} 범위를 확인하세요 (최대 128).")
        if isinstance(value.get("hatches"), list):
            require(
                all(h is None or (isinstance(h, str) and len(h) <= 16) for h in value["hatches"]),
                "hatches는 무늬별 16자 이내입니다.",
            )
        if isinstance(value.get("hatch"), str):
            require(len(value["hatch"]) <= 16, "hatch는 16자 이내로 지정하세요.")
    if isinstance(value, (dict, list)):
        require(len(value) <= 1024, "한 목록의 항목 수는 최대 1024개입니다.")
        values = value.values() if isinstance(value, dict) else value
        return 1 + sum(limits(v, depth + 1) for v in values)
    if isinstance(value, str):
        require(len(value) <= 2048, "문자열은 2048자 이내로 입력하세요.")
    if type(value) in (int, float):
        require(math.isfinite(value) and abs(value) <= 1e100, "유한한 숫자가 필요합니다.")
    return 1


def interval(name, v):
    a, b = pt(v)
    require(a < b, f"{name} 범위는 [작은 값, 큰 값] 순서여야 합니다.")
    return [a, b]


def graph_refs(s):
    """@이름, @이름.x, @이름.y를 렌더링 직전에 한 번만 해석한다."""
    functions = s.get("functions", {})
    points = {}
    for k, v in functions.items():
        require(re.fullmatch(r"[A-Za-z]\w*", k) and isinstance(v, str), f"함수 이름 또는 식 오류 {k!r}")
        _compile(v, ("x",))

    def replace(v):
        if isinstance(v, list):
            return [replace(t) for t in v]
        if isinstance(v, dict):
            return {k: replace(t) for k, t in v.items()}
        if not isinstance(v, str) or not v.startswith("@"):
            return v
        key, dot, axis = v[1:].partition(".")
        if key in functions and not dot:
            return functions[key]
        require(key in points and (not dot or axis in ("x", "y")), f"알 수 없는 참조 {v!r}")
        return list(points[key]) if not dot else points[key][int(axis == "y")]

    for k, v in s.get("points", {}).items():
        require(re.fullmatch(r"[A-Za-z]\w*", k) and k not in functions, f"점 이름 오류 {k!r}")
        points[k] = resolve_point(replace(v))
    if functions or points:
        for el in s.get("elements", []):
            for k, v in el.items():
                if k in ("label", "text", "xlabel", "ylabel") and isinstance(v, str) and v.startswith("@"):
                    el[k] = f"${num(replace(v)):g}$"
                elif k not in ("label", "text", "xlabel", "ylabel"):
                    el[k] = replace(v)


def check_graph(s):
    graph_refs(s)
    for key in ("xlim", "ylim"):
        s[key] = interval(key, s.get(key, [-5, 5]))
    require(s.get("aspect", "equal") in ("equal", "auto"), "aspect는 equal 또는 auto입니다.")
    ends = {}
    budget = 0
    elements = s.get("elements", [])
    require(isinstance(elements, list) and len(elements) <= 512, "elements는 512개 이하의 배열입니다.")
    for i, e in enumerate(elements):
        require(isinstance(e, dict), f"elements[{i}]에는 객체가 필요합니다.")
        k = e.get("kind")

        def test(cond, msg):
            require(cond, f"elements[{i}] {k}: {msg}")

        for key in ["r", "w", "h", "wavelength", "spacing", "length", "dr", "r0"]:
            if key in e:
                test(num(e[key]) > 0, f"{key}는 양수여야 합니다.")
        for key in ["n", "coils"]:
            if key in e:
                test(type(e[key]) is int and 1 <= e[key] <= 256, f"{key}는 1~256 정수여야 합니다.")
        if k in ("polyline", "ray", "smooth", "wire", "front", "polygon"):
            pp = [pt(p) for p in e["points"]]
            test(len(pp) >= (3 if k == "polygon" else 2), "points 개수가 부족합니다.")
            test(all(a != b for a, b in zip(pp, pp[1:])), "구간 양끝이 같을 수 없습니다.")
        if k in ("element", "spring", "ground", "segment", "dim", "arrow"):
            test(pt(e["from"]) != pt(e["to"]), "구간 양끝이 같을 수 없습니다.")
        if k == "line" and "through" in e:
            test(
                len(e["through"]) == 2 and pt(e["through"][0]) != pt(e["through"][1]),
                "직선에는 서로 다른 두 점이 필요합니다.",
            )
        if k == "implicit":
            budget += 512
        if k == "field":
            w, h = num(e["w"]), num(e["h"])
            spacing = num(e.get("spacing", min(w, h) / 3))
            budget += max(1, round(w / spacing)) * max(1, round(h / spacing))
        if k == "atom":
            test(all(type(x) is int and 0 <= x <= 128 for x in e["shells"]), "전자 수는 0~128의 정수입니다.")
            budget += sum(e["shells"])
        if k in ("function", "wave", "region") and "domain" in e:
            e["domain"] = interval("domain", e["domain"])
        if k == "tick":
            test(e["axis"] in ("x", "y"), "axis는 x 또는 y입니다.")
        if k == "angle":
            test(pt(e["vertex"]) not in (pt(e["from"]), pt(e["to"])), "각의 꼭짓점과 방향점이 같습니다.")
        if k in ("line", "tangent", "param", "implicit", "wave") and e.get("label"):
            test("label_at" in e, "label을 쓰면 label_at 위치가 필요합니다.")
            pt(e["label_at"])

        def mark(p, kind):
            key = tuple(round(x, 11) for x in p)
            test(key not in ends or ends[key] == kind, f"{key}에 열린 끝점과 닫힌 끝점이 동시에 있습니다.")
            ends[key] = kind

        if k == "function":
            fn = _compile(e["expr"], ("x",))
            for key in ("open_ends", "closed_ends"):
                for value in e.get(key, []):
                    x = num(value)
                    test(
                        any(math.isclose(x, z, abs_tol=1e-12) for z in e.get("domain", s["xlim"])),
                        "끝점은 domain 경계에 있어야 합니다.",
                    )
                    mark((x, num(fn(x=x))), key == "open_ends")
        if k in ("point", "guides"):
            test(
                sum(key in e for key in ("at", "on", "intersect")) == 1, "at, on, intersect 중 하나만 지정하세요."
            )
            p = resolve_point(e)
            if k == "point":
                fill = e.get("fill", "filled")
                test(fill in ("filled", "open", "none"), "fill은 filled, open 또는 none입니다.")
                if fill != "none":
                    mark(p, fill == "open")
            e.update(at=list(p))
            for field in ("on", "intersect", "bracket"):
                e.pop(field, None)
        if k == "param" and "t" in e:
            e["t"] = interval("t", e["t"])
        if k in ("tick", "guides") and isinstance(s.get("axes"), dict):
            e.setdefault("axes_at", s["axes"].get("at", [0, 0]))
        budget += len(e.get("items", [])) + int(e.get("coils", 0)) + int(e.get("n", 0))
        test(budget <= 4096, "도형 개수가 너무 많습니다.")


def check_chart(s):
    kind = s.get("kind", "bar")
    if kind in ("bar", "line", "stacked", "dot"):
        cats = s["categories"]
        require(isinstance(cats, list) and cats, "chart categories가 비었거나 배열이 아닙니다.")
        require(isinstance(s["series"], list) and s["series"], "chart series가 비었거나 배열이 아닙니다.")
        for sr in s["series"]:
            require(len(sr["values"]) == len(cats), "chart: values 개수와 categories 개수가 다릅니다.")
            sr["values"] = [num(v) for v in sr["values"]]
        if "bar_width" in s:
            s["bar_width"] = num(s["bar_width"])
            require(0 < num(s["bar_width"]) <= 1, "bar_width는 0 초과 1 이하입니다.")
        require(len(cats) * len(s["series"]) <= 2048, "도표 자료가 너무 많습니다.")
        if kind == "stacked" and s.get("percent"):
            for values in zip(*(sr["values"] for sr in s["series"])):
                require(
                    min(values) >= 0 and sum(values) > 0, "백분율 값은 음수가 될 수 없고 합은 양수여야 합니다."
                )
    if kind == "pie":
        s["values"] = [num(v) for v in s["values"]]
        require(
            s["values"] and min(s["values"]) >= 0 and sum(s["values"]) > 0,
            "원그래프는 음수 없이 합이 양수여야 합니다.",
        )
        for field in ("labels", "fills", "hatches", "legend_items"):
            if field in s:
                require(len(s[field]) == len(s["values"]), f"pie {field}와 values 개수가 다릅니다.")
        ratio = s.get("donut", False)
        if type(ratio) is not bool:
            require(0 <= num(ratio) < 1, "donut은 0 이상 1 미만입니다.")
    if kind == "climate":
        n = len(s.get("categories", range(12)))
        require(n and len(s["temp"]) == len(s["precip"]) == n, f"기온과 강수량은 각각 {n}개가 필요합니다.")
        for key in ("temp", "precip"):
            s[key] = [num(v) for v in s[key]]
        for key in ("temp_range", "precip_range"):
            if key in s:
                s[key] = interval(key, s[key])
    if kind == "pyramid":
        n = len(s["groups"])
        require(n > 0, "groups가 비었습니다.")
        for prefix in ("", "compare_"):
            a, b = prefix + "male", prefix + "female"
            if prefix and a not in s and b not in s:
                continue
            for field in (a, b):
                s[field] = [num(v) for v in s[field]]
                require(
                    len(s[field]) == n and min(s[field]) >= 0, "연령층 수와 남녀 값의 개수 및 부호를 확인하세요."
                )
            if s.get("percent", True):
                total = math.fsum(s[a] + s[b])
                require(
                    abs(total - 100) <= min(0.1 * n, 1) + 1e-9,
                    f"인구 구성비 {prefix}합 {total:g}%가 100%와 다릅니다.",
                )
    for key in ("xlim", "ylim"):
        if key in s:
            s[key] = interval(key, s[key])
    require(
        s.get("grid", False) in (True, False, "both", "x", "y"), "grid는 true, false, x, y, both 중 하나입니다."
    )


def table_cells(s):
    """병합된 영역을 포함한 행렬을 만든 뒤 빈칸·중복·범위 초과를 검사한다."""
    rows = ([s["header"]] if s.get("header") else []) + s["rows"]
    require(
        0 < len(rows) <= 128 and all(isinstance(r, list) and r for r in rows),
        "table rows는 1~128개의 비어 있지 않은 행이어야 합니다.",
    )
    covered = set()
    cells = []
    nc = None
    for i, row in enumerate(rows):
        j = 0
        for raw in row:
            while (i, j) in covered:
                j += 1
            cell = raw if isinstance(raw, dict) else {"text": "" if raw is None else raw}
            cs, rs = cell.get("colspan", 1), cell.get("rowspan", 1)
            require(type(rs) is int and 1 <= rs <= len(rows) - i, f"rows[{i}] rowspan 범위 오류")
            require(type(cs) is int and 1 <= cs <= 64 and j + cs <= 64, f"rows[{i}] colspan 범위 오류")
            for r in range(i, i + rs):
                for c in range(j, j + cs):
                    require((r, c) not in covered, f"rows[{i}] 병합 범위 중복")
                    covered.add((r, c))
            cells.append((i, j, rs, cs, cell))
            j += cs
        if nc is None:
            nc = j
        require(all((i, k) in covered for k in range(nc)) and j <= nc, f"rows[{i}] 열 개수가 첫 행과 다릅니다.")
    if "col_widths" in s:
        require(
            len(s["col_widths"]) == nc and all(num(x) > 0 for x in s["col_widths"]),
            "col_widths와 열 개수를 확인하세요.",
        )
    return rows, nc, cells


def validate(spec):
    require(isinstance(spec, dict), "최상위 JSON은 객체여야 합니다.")
    require(limits(spec) <= 16000, "명세 항목 개수 한도 초과")
    require(
        type(spec.get("version", 1)) is int and spec.get("version", 1) == 1, "지원하는 명세 version은 1입니다."
    )
    s = copy.deepcopy(spec)

    def check(d):
        require(isinstance(d, dict), "각 패널은 객체여야 합니다.")
        t = d["type"]
        for key in ("width_mm", "height_mm"):
            if key in d:
                d[key] = num(d[key])
                require(5 <= d[key] <= 420, f"{key}는 5~420 mm입니다.")
        if t == "graph":
            check_graph(d)
        elif t == "chart":
            check_chart(d)
        elif t == "table":
            table_cells(d)
        elif t == "panels":
            n = len(d["panels"])
            require(1 <= n <= 8, "panels는 1~8개 패널을 지원합니다.")
            require("captions" not in d or len(d["captions"]) == n, "captions와 panels 개수가 다릅니다.")
            require(0 <= d.get("gap_mm", 6) <= 100, "gap_mm 범위 오류")
            for panel in d["panels"]:
                require(
                    isinstance(panel, dict) and panel.get("type") != "panels", "panels 중첩은 지원하지 않습니다."
                )
                check(panel)
        elif t == "ternary":
            require(type(d.get("step", 20)) is int and 1 <= d.get("step", 20) < 100, "step은 1~99 정수입니다.")
            require(len(d.get("axes", ["a", "b", "c"])) == 3, "삼각 그래프 축 이름은 3개입니다.")
            for v in d.get("arrows", []):
                require(
                    len(v) == 2
                    and v[0] != v[1]
                    and all(type(i) is int and 0 <= i < len(d.get("points", [])) for i in v),
                    "삼각 그래프 화살표는 서로 다른 두 점의 인덱스가 필요합니다.",
                )
            for p in d.get("points", []):
                vals = [num(p[k]) for k in "abc"]
                require(min(vals) >= 0 and max(vals) <= 100, "각 구성비는 0~100입니다.")
                require(sum(vals) > 0, "삼각 그래프 구성비 합은 양수여야 합니다.")
                p.update(zip("abc", vals))
        elif t == "pedigree":
            require(d["individuals"], "individuals가 비었습니다.")
            for p in [*d["individuals"].values(), *d.get("legend", [])]:
                require(p.get("sex") in ("M", "F"), "가계도 sex는 M 또는 F입니다.")
            for fam in d.get("families", []):
                require(len(fam["parents"]) == 2 and fam["kids"], "parents 두 명과 kids가 필요합니다.")
        elif t == "map":
            if "extent" in d:
                x, y, a, b = map(num, d["extent"])
                require(-180 <= x < y <= 180 and -90 <= a < b <= 90, "extent 범위 오류")
                d["extent"] = [x, y, a, b]
            require(d.get("detail", "50m") in ("korea", "50m", "110m"), "지도 detail 값 오류")
            for q in [*d.get("points", []), *d.get("texts", []), *d.get("callouts", [])]:
                require(-180 <= q["lon"] <= 180 and -90 <= q["lat"] <= 90, "지도 위·경도 오류")
            for route in d.get("routes", []):
                require(len(route["points"]) >= 2, "경로에는 두 지점이 필요합니다.")
        elif t == "timeline":
            require(num(d["start"]) < num(d["end"]), "연표 시작은 끝보다 앞서야 합니다.")
            for period in d.get("periods", []):
                require(num(period["from"]) < num(period["to"]), "연표 구간 오류")
                lv = period.get("level")
                require(lv is None or type(lv) is int and 0 <= lv <= 64, "level 범위 오류")
        elif t == "solid":
            require(all(len(v) == 3 for v in d["vertices"].values()), "입체 좌표는 세 값입니다.")
            require(
                all(num(c["r"]) > 0 for k in ("ellipses", "spheres") for c in d.get(k, [])),
                "반지름은 양수여야 합니다.",
            )

    check(s)
    return s
