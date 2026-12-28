"""독립 검증. 기본은 임시 폴더, 결과 보관은 --out 새_경로, 글꼴 교차 검사는 --matrix."""

import argparse
import contextlib
import io
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / "tests/regression"
sys.path.insert(0, str(ROOT / "scripts"))
import sfig as s  # noqa: E402


def read(p):
    return json.loads(p.read_text(encoding="utf8"))


def ensure(ok, msg):
    if not ok:
        raise AssertionError(msg)


def rgb(path):
    with Image.open(path) as im:
        return im.convert("RGB")


def different(a, b):
    return a.size != b.size or ImageChops.difference(a, b).getbbox() is not None


def export_info(path, spec, dpi=300):
    doc = ET.parse(path).getroot()
    ids = [node.get("id") for node in doc.iter() if node.get("id")]
    ensure(len(ids) == len(set(ids)), f"SVG id 중복 {path.name}")
    mm = [float(doc.get(attr).removesuffix("pt")) * 25.4 / 72 for attr in ["width", "height"]]
    for i, k in enumerate(("width_mm", "height_mm")):
        if k in spec:
            ensure(abs(mm[i] - spec[k]) < 1e-6, f"SVG {path.name} {k} {mm}")
    with Image.open(path.with_suffix(".png")) as im:
        ensure(im.size == tuple(round(v * dpi / 25.4) for v in mm), f"PNG 픽셀 수 {path.stem}, {im.size}, {mm}")
        measured = [25.4 * px / d for px, d in zip(im.size, im.info["dpi"])]
        ensure(all(abs(actual - dpi) < 0.02 for actual in im.info["dpi"]), f"dpi {path.name}")
        ink = ImageChops.invert(im.convert("L")).getbbox()
        ensure(
            ink is not None and ink[0] > 0 and ink[1] > 0 and ink[2] < im.width and ink[3] < im.height,
            f"빈 그림 또는 가장자리 잘림 {path.name} {ink}",
        )
        return dict(svg_mm=mm, png_mm=measured, px=im.size)


def verify(root, matrix=False):
    results = {}

    def run(d, group, name, dpi=300, strict=True):
        path = root / group / (name + ".svg")
        _, warn = s.render(d, path, dpi=dpi, strict=strict)
        if strict:
            ensure(not warn, f"{name} {warn}")
        results[group + "/" + name] = dict(warnings=warn, **export_info(path, d, dpi))
        return rgb(path.with_suffix(".png"))

    e = read(R / "expect.json")
    probes = sorted((R / "probes").glob("*.json"))
    ensure(len(probes) == 40, "경계 사례 누락")
    for i, p in enumerate(probes, 1):
        path = root / "probes" / (p.stem + ".svg")
        expected = 0 if i in e["success"] else 3 if i in e["warnings"] else 1
        diagnostic = e["diagnostics"][i - 1]
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            rc = s.main(["sfig", str(p), str(path), "--strict"])
        msg = err.getvalue().strip()
        ensure(rc == expected and diagnostic in msg and "Traceback" not in msg, f"{p.stem} {rc} {msg}")
        if rc == 1:
            ensure(msg.startswith("ERROR ") and "\n" not in msg, msg)
        for ext in (".svg", ".png"):
            ensure(path.with_suffix(ext).exists() == (rc == 0), p.stem)
        results[p.stem] = dict(rc=rc, message=msg)
    print("경계 사례 40/40 통과")
    kinds = set()

    def record(d):
        if d["type"] == "panels":
            for panel in d["panels"]:
                record(panel)
        if d["type"] == "graph":
            kinds.update(v["kind"] for v in d.get("elements", []))

    for name, folder, pat, count in [
        ("examples", ROOT / "examples", "*.json", None),
        ("valid", ROOT / "tests/cases", "ok_*.json", 7),
        ("new", R / "new", "*.json", 7),
        ("features", R / "features", "*.json", 3),
    ]:
        paths = sorted(folder.glob(pat))
        if name == "examples":
            # All original fixtures stay covered. Also exercise every new contribution.
            core = set((R / "core_examples.txt").read_text(encoding="utf-8").splitlines())
            ensure(len(core) == 41, "기본 예제 목록이 바뀌었습니다.")
            missing = core - {p.name for p in paths}
            ensure(not missing, f"기본 예제 누락 {sorted(missing)}")
            count = len(paths)
        else:
            ensure(len(paths) == count, name)
        for p in paths:
            d = read(p)
            record(d)
            run(d, name, p.stem)
            ensure(read(p) == d, "입력 객체 변경 " + p.name)
        print(f"{name} {count}/{count} SVG·PNG 크기, 여백 및 경고 검사 통과")
    ensure(kinds == set(s.GRAPH_KINDS), f"미검사 {set(s.GRAPH_KINDS) - kinds}")
    print(f"그래프 요소 {len(kinds)}/{len(s.GRAPH_KINDS)} 종류 실행")
    options = sorted((R / "options").glob("*-a.json"))
    ensure(len(options) == 13, "옵션 사례 누락")
    for p in options:
        images = [
            run(read(p.with_name(p.name.replace("-a.", f"-{side}."))), "options", p.stem[:-1] + side, strict=True)
            for side in "ab"
        ]
        ensure(different(*images), "옵션 미반영 " + p.stem)
    print("옵션 대조 13/13 쌍 RGB 변화 확인")
    # 싱가포르의 경우 배경 해상도 변화만으로 통과하지 않도록 50m와 대조한다.
    maps = {}
    for preset, code in [
        ("world", "SGP"),
        ("korea", "KOR"),
        ("korean_peninsula", "PRK"),
        ("europe", "FRA"),
        ("europe", "프랑스"),
        ("europe", "NOR"),
        ("southeast_asia", "SGP"),
    ]:
        d = dict(type="map", preset=preset)
        name = preset + "-" + code
        base = run({**d, **({"detail": "50m"} if preset == "world" else {})}, "maps", name + "-ref")
        d["highlight"] = [{"country": code, "fill": "black"}]
        maps[name] = run(d, "maps", name)
        ensure(different(base, maps[name]), name)
    ensure(not different(maps["europe-FRA"], maps["europe-프랑스"]), "프랑스 이름 대응")
    print("지도 강조 7/7 통과, FRA와 프랑스 픽셀 일치")
    for key, n in [("world_110m", 177), ("world_50m", 237), ("korea_admin1", 17), ("korea_outline", 2)]:
        data = read(ROOT / "assets" / (key + ".json"))
        ensure(len(data) == n, key)
        rings = data.values() if isinstance(data, dict) else [row["rings"] for row in data]
        for group in rings:
            for ring in group:
                ensure(
                    len(ring) >= 4
                    and ring[0] == ring[-1]
                    and all(-180 <= x <= 180 and -90 <= y <= 90 for x, y in ring),
                    key,
                )
    bad = [
        dict(type="map", preset="world", detail="110m", highlight=[{"country": "SGP"}]),
        dict(type="map", preset="world", highlight=[{"country": "-99"}]),
        dict(type="graph", version=8),
        dict(type="graph", xlim=[0, 0.00001]),
        dict(type="graph", elements=[dict(kind="field", at=[0, 0], w=1, h=2, spacing=0.00001)]),
        dict(type="graph", elements=[dict(kind="function", expr="x" * 513)]),
        dict(type="graph", elements=[dict(kind="function", expr="sin(x,x)")]),
        dict(type="graph", elements=[dict(kind="function", expr="x.__class__")]),
        dict(type="graph", elements=[dict(kind="function", expr="abs(x)", label="q", label_pos="wrong")]),
        dict(type="chart", kind="pie", values=[1, -1]),
        dict(type="chart", kind="pyramid", groups=["a"], male=[40], female=[45]),
        dict(type="table", rows=[[{"text": "A", "colspan": 2}], [1]]),
        dict(type="graph", elements=[dict(kind="point", on="log(x)", x=-2)]),
        dict(type="graph", elements=[dict(kind="point", at=[0, 1])], width_mm=420, height_mm=420),
    ]
    sentinel = root / "keep.png"
    sentinel.write_bytes(b"keep")
    open_ids = set(s.plt.get_fignums())
    for i, d in enumerate(bad):
        try:
            s.render(d, sentinel, dpi=1200 if i == len(bad) - 1 else 300)
        except s.SpecError:
            pass
        else:
            raise AssertionError(f"잘못된 입력 통과 {i}")
    _, warn = s.render(read(probes[15]), sentinel, strict=True)
    ensure(warn and sentinel.read_bytes() == b"keep", "strict 기존 출력 변경")
    sentinel.unlink()
    ensure(set(s.plt.get_fignums()) == open_ids, "figure 누수")
    print(f"추가 오류 입력 {len(bad)}건 거부, 기존 파일 보존과 figure 정리 확인")
    if sys.platform.startswith(("linux", "darwin")):
        guard = ROOT / "scripts" / "render_checked.py"
        for idx, (src, opts, code, needle) in enumerate(
            [
                (ROOT / "examples/math_area.json", [], 0, ""),
                (probes[15], [], 3, "겹침"),
                (probes[0], [], 1, "접선"),
                (ROOT / "examples/math_area.json", ["--timeout", "0.01"], 1, "시간 한도"),
                (ROOT / "examples/math_area.json", ["--memory-mb", "16"], 1, "메모리 한도"),
            ]
        ):
            target = root / f"guard-{idx}.svg"
            proc = subprocess.run(
                [sys.executable, str(guard), str(src), str(target), *opts],
                capture_output=True,
                text=True,
                timeout=40,
            )
            ensure(proc.returncode == code and needle in proc.stderr, f"외부 입력 실행기 {idx} {proc.stderr}")
            ensure(
                all(target.with_suffix(suffix).exists() == (code == 0) for suffix in (".svg", ".png")),
                f"외부 입력 실행기 저장 {idx}",
            )
        print("별도 프로세스 5/5 경고, 오류, 시간·메모리 초과 및 성공 확인")
    for dpi in [72, 144, 600, 1200]:
        run(read(ROOT / "examples/math_area.json"), "dpi", str(dpi), dpi)
    if matrix:
        names = [
            "earth_ts_diagram",
            "math_piecewise",
            "soc_stacked_mobility",
            "math_exp_log",
            "soc_ternary_industry",
            "phys_collision_panels",
            "phys_circuit",
            "phys_incline_pulley",
        ]
        candidates = [font for font in s.KOREAN_SERIF if s._pick_font([font]) == font]
        ensure(candidates, "한글 명조 글꼴이 필요합니다.")
        saved = s.KOREAN_SERIF
        try:
            for font in candidates:
                s.KOREAN_SERIF = [font]
                for name in names:
                    outputs = []
                    for dpi in [72, 100, 144, 300]:
                        with s.matplotlib.rc_context({"figure.dpi": dpi}):
                            outputs.append(
                                run(read(ROOT / "examples" / (name + ".json")), "matrix", f"{font}-{name}-{dpi}")
                            )
                    ensure(
                        not any(different(outputs[0], im) for im in outputs[1:]),
                        "배치 dpi에 따라 픽셀 변화 " + name,
                    )
        finally:
            s.KOREAN_SERIF = saved
        print(f"글꼴 {candidates} 환경 배치 {len(candidates) * len(names) * 4}건 통과")
    (root / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--matrix", action="store_true")
    args = parser.parse_args()
    if args.out:
        args.out.mkdir(parents=True, exist_ok=False)
        verify(args.out, args.matrix)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            verify(Path(tmp), args.matrix)


if __name__ == "__main__":
    main()
