"""문항 JSON 하나로 HWPX와 DOCX를 만들고, 삽입한 그림과 본문을 검증한다."""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from check_exam import verify
from exam_layout import DPI, load_exam, plan, require, save_json


def render(spec, folder, guarded):
    out = folder / "figures"
    out.mkdir()
    if not guarded:
        import sfig
    for i, q in enumerate(spec["items"], 1):
        if "figure" not in q:
            continue
        key = f"Q{i:02}"
        src = out / (key + ".json")
        dest = out / (key + ".svg")
        save_json(src, q["figure"])
        try:
            if guarded:
                cmd = [
                    sys.executable,
                    str(Path(__file__).resolve().with_name("render_checked.py")),
                    str(src),
                    str(dest),
                    "--dpi",
                    str(DPI),
                ]
                proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
                require(proc.returncode == 0, proc.stderr.strip() or "렌더링 실행 실패")
            else:
                _, warnings = sfig.render(q["figure"], dest, dpi=DPI, strict=True)
                require(not warnings, " / ".join(warnings))
        except Exception as e:
            raise ValueError(f"{key} 그림 생성 실패 — {e}") from e


def build(source, destination, guarded=False, *, student=False):
    from exam_formats import hancom, word

    dest = Path(destination).absolute()
    require(
        not dest.exists() and not dest.is_symlink(),
        "기존 폴더를 덮어쓰지 않습니다. 새 출력 폴더 이름을 지정하세요.",
    )
    spec = load_exam(source)
    if student:
        spec["solutions"] = False
    if not spec["solutions"]:
        for q in spec["items"]:
            for field in ("answer", "why", "topic"):
                q.pop(field, None)
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Publish a complete pair only after all figures, document links and dimensions pass.
    with tempfile.TemporaryDirectory(dir=dest.parent) as d:
        folder = Path(d) / "result"
        folder.mkdir()
        save_json(folder / "exam.json", spec)
        render(spec, folder, guarded)
        layout = plan(spec, folder)
        hancom(spec, layout, folder)
        word(spec, layout, folder)
        report = verify(folder, spec, layout)
        save_json(folder / "report.json", report)
        require(
            not dest.exists() and not dest.is_symlink(), "출력 경로가 이미 생겼습니다."
        )
        folder.rename(dest)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="문항집 JSON")
    parser.add_argument("out", type=Path, help="새로 만들 출력 폴더")
    parser.add_argument(
        "--guarded",
        action="store_true",
        help="외부 명세의 렌더링 시간과 메모리 제한 (macOS/Linux)",
    )
    parser.add_argument(
        "--student",
        action="store_true",
        help="원본은 유지하고 정답·해설·해설 소제목을 뺀 학생용 문서 생성",
    )
    args = parser.parse_args()
    result = build(args.input, args.out, args.guarded, student=args.student)
    print(
        f"OK {result['questions']}문항, 그림 {len(result['figures'])}개, {result['paper']} 예상 {result['planned_pages']}쪽. HWPX·DOCX 내부 검사 통과"
    )
    for note in result["notes"]:
        print("NOTE", note)
    print(args.out / "exam.hwpx")
    print(args.out / "exam.docx")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001 - CLI reports dependency and file errors
        print("ERROR", str(e)[:600], file=sys.stderr)
        sys.exit(1)
