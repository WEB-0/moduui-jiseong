"""스킬 자체 점검: python tests/run_tests.py
- examples/*.json 과 tests/cases/ok_*.json 은 경고 0개로 렌더링되어야 한다.
- 나머지 tests/cases/*.json 은 잘못된 입력: EXPECT에 적힌 ERROR/WARN 문구가 나와야 한다.
"""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SFIG = ROOT / "scripts" / "sfig.py"
EXPECT = {
    "arrow_overlap": "WARN 라벨이 화살표와 겹침",
    "bad_chart_kind": "ERROR chart: 알 수 없는 kind",
    "bad_country": "ERROR map highlight",
    "bad_expr": "ERROR 허용되지 않는",
    "bad_preset": "ERROR map: 알 수 없는 preset",
    "bad_province": "혹시 경기",
    "bad_type": "혹시 graph",
    "broken": "ERROR JSON 문법 오류",
    "len_mismatch": "values 개수",
    "missing_key": "필수 키 'r'",
    "no_root": "ERROR 교점 탐색 실패",
    "ternary_sum": "WARN 삼각 그래프",
    "unknown_kind": "혹시 circle",
}


def run(spec, out):
    p = subprocess.run([sys.executable, str(SFIG), str(spec), str(out), "--strict"], capture_output=True, text=True)
    return p.returncode, p.stderr


def main():
    fails = 0
    with tempfile.TemporaryDirectory() as tmp:
        good = sorted((ROOT / "examples").glob("*.json")) + sorted((ROOT / "tests" / "cases").glob("ok_*.json"))
        for f in good:
            rc, err = run(f, Path(tmp) / (f.stem + ".svg"))
            if rc != 0:
                fails += 1
                print(f"FAIL {f.name}: {err.strip().splitlines()[-1] if err.strip() else rc}")
        for name, needle in EXPECT.items():
            rc, err = run(ROOT / "tests" / "cases" / f"{name}.json", Path(tmp) / f"{name}.svg")
            if rc == 0 or needle not in err:
                fails += 1
                print(f"FAIL {name}: 기대한 문구 {needle!r} 없음 → {err.strip()[-200:]}")
    total = len(good) + len(EXPECT)
    print(f"{total - fails}/{total} 통과")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
