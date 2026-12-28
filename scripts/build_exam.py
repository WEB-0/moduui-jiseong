"""문항 JSON 하나로 HWPX와 DOCX를 만들고, 삽입한 그림과 본문을 검증한다."""

import argparse
import random
import re
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

from check_exam import verify
from exam_layout import DPI, answer_label, load_exam, plan, require, save_json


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


# NFKC 전체 변환은 선택지 기호 ①까지 문항 번호 1로 바꾼다.
_ITEM_SYMBOLS = str.maketrans("０１２３４５６７８９，、－–—~～〜", "0123456789,,------")


def select_questions(items, selection, *, option="--items"):
    """1부터 시작하는 문항 번호와 범위를 지정한 순서대로 선택한다."""
    chosen = []
    seen = set()
    for part in selection.translate(_ITEM_SYMBOLS).split(","):
        match = re.fullmatch(r"([0-9]{1,3})(?:\s*-\s*([0-9]{1,3}))?", part.strip())
        require(match, f"{option}에는 3,1-2처럼 문항 번호와 범위를 적으세요.")
        first = int(match[1])
        last = int(match[2] or match[1])
        require(
            1 <= first <= last <= len(items),
            f"문항 범위 {part.strip()} 오류. 1~{len(items)}번 안에서 작은 번호부터 지정하세요.",
        )
        for number in range(first, last + 1):
            require(number not in seen, f"{number}번 문항을 중복 지정했습니다.")
            seen.add(number)
            chosen.append(items[number - 1])
    return chosen


def subject_key(name):
    return unicodedata.normalize("NFC", name.strip())


def list_subjects(source):
    groups = {}
    for number, item in enumerate(load_exam(source)["items"], 1):
        groups.setdefault(subject_key(item["subject"]), []).append(str(number))
    for name, numbers in groups.items():
        print(f"{name} ({len(numbers)}문항)  {','.join(numbers)}")


def select_subjects(items, subjects):
    """과목명을 한글 정규화한 뒤 원본 문항 순서대로 골라낸다."""
    wanted = {subject_key(name) for name in subjects}
    require(wanted and "" not in wanted, "과목 이름을 입력하세요.")
    available = {subject_key(q["subject"]) for q in items}
    missing = wanted - available
    if missing:
        raise ValueError(
            "원본에 없는 과목 " + ", ".join(sorted(missing))
            + ". 선택 가능한 과목은 " + ", ".join(sorted(available)) + "입니다."
        )
    return [q for q in items if subject_key(q["subject"]) in wanted]


def filter_items(items, selection, subjects, exclude):
    require(sum(v is not None for v in (selection, subjects, exclude)) <= 1,
            "--items, --subject, --exclude-items 중 하나만 지정하세요.")
    if exclude is not None:
        omitted = set(select_questions(range(len(items)), exclude, option="--exclude-items"))
        require(len(omitted) < len(items), "모든 문항을 제외할 수 없습니다.")
        return [item for i, item in enumerate(items) if i not in omitted]
    if subjects is not None:
        return select_subjects(items, subjects)
    if selection is not None:
        return select_questions(items, selection)
    return items


def selected_items(items, selection, subjects, exclude=None, seed=None, limit=None, skip=0, kind=None,
                   per_subject=None):
    chosen = filter_items(items, selection, subjects, exclude)
    if per_subject is not None:
        require(per_subject > 0, "과목별 문항 수는 1 이상이어야 합니다.")
        require(not skip and limit is None, "--per-subject는 --skip, --limit과 함께 쓸 수 없습니다.")
        # 유형을 거른 뒤 한 문제도 남지 않은 과목도 확인한다.
        remaining = dict.fromkeys((subject_key(q["subject"]) for q in chosen), per_subject)
    if kind is not None:
        require(kind in ("choice", "short"), "문항 유형은 choice 또는 short로 지정하세요.")
        chosen = [q for q in chosen if ("choices" in q) == (kind == "choice")]
        require(chosen, "선택한 범위에 요청한 유형의 문항이 없습니다.")
    if seed is not None:
        chosen = chosen.copy()
        random.Random(seed).shuffle(chosen)
    if per_subject is not None:
        balanced = []
        for item in chosen:
            key = subject_key(item["subject"])
            if remaining[key]:
                balanced.append(item)
                remaining[key] -= 1
        missing = [f"{key} {n}문항" for key, n in remaining.items() if n]
        require(not missing, "부족한 문항 수 — " + ", ".join(missing))
        return balanced
    require(0 <= skip < len(chosen), f"건너뛸 문항 수는 0~{len(chosen) - 1} 사이로 지정하세요.")
    chosen = chosen[skip:]
    if limit is not None:
        require(1 <= limit <= len(chosen), f"문항 수는 1~{len(chosen)} 사이로 지정하세요.")
        return chosen[:limit]
    return chosen


def list_items(source, selection, subjects, exclude=None, seed=None, limit=None, skip=0, kind=None,
               per_subject=None):
    items = load_exam(source)["items"]
    # 내용이 같은 문항도 각각의 원본 번호를 유지한다.
    numbers = {id(q): n for n, q in enumerate(items, 1)}
    for q in selected_items(items, selection, subjects, exclude, seed, limit, skip, kind, per_subject):
        prompt = " ".join(q["ask"].split())
        print(f"{numbers[id(q)]}. [{q['subject']}] {prompt}")


def build(source, destination, guarded=False, *, student=False, selection=None, subjects=None, exclude=None, seed=None, limit=None, skip=0, kind=None, paper=None, answer_key=False, per_subject=None):
    from exam_formats import hancom, word

    dest = Path(destination).absolute()
    require(
        not dest.exists() and not dest.is_symlink(),
        "기존 폴더를 덮어쓰지 않습니다. 새 출력 폴더 이름을 지정하세요.",
    )
    spec = load_exam(source)
    if answer_key:
        require(not student and spec["solutions"], "학생용 시험지에는 정답표를 만들 수 없습니다.")
    if paper is not None:
        require(paper in ("A4", "A5"), "용지는 A4 또는 A5로 지정하세요.")
        spec["paper"] = paper
    numbers = {id(item): n for n, item in enumerate(spec["items"], 1)}
    spec["items"] = selected_items(spec["items"], selection, subjects, exclude, seed, limit, skip, kind, per_subject)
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
        report["source_numbers"] = [numbers[id(item)] for item in spec["items"]]
        save_json(folder / "source_numbers.json", report["source_numbers"])
        save_json(folder / "report.json", report)
        if answer_key:
            rows = [
                f"{i:02}번 (원본 {numbers[id(q)]}번)  {answer_label(q)}"
                for i, q in enumerate(spec["items"], 1)
            ]
            (folder / "answer-key.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
        require(
            not dest.exists() and not dest.is_symlink(), "출력 경로가 이미 생겼습니다."
        )
        folder.rename(dest)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="문항집 JSON")
    parser.add_argument("out", type=Path, nargs="?", help="새로 만들 출력 폴더 (목록 조회 시 생략)")
    parser.add_argument(
        "--list-items", action="store_true", help="문서를 만들지 않고 원본 번호·과목·질문만 출력",
    )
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
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--subject",
        action="append",
        metavar="과목명",
        help="이 과목의 문항을 원본 순서대로 선택. 여러 과목은 --subject를 반복",
    )
    group.add_argument(
        "--items",
        metavar="N,M-K",
        help="원본에서 고를 문항 번호 또는 범위. 예를 들어 5,2-4 또는 5,2~4는 5·2·3·4번 순서",
    )
    group.add_argument(
        "--exclude-items", metavar="N,M-K", help="원본 번호로 지정한 문항만 빼고 나머지는 원본 순서 유지",
    )
    parser.add_argument(
        "--list-subjects", action="store_true", help="과목별 문항 수와 원본 번호만 출력",
    )
    parser.add_argument("--answer-key", action="store_true",
                        help="교사용 출력에 배치 순서와 원본 번호를 함께 적은 정답표 추가")
    parser.add_argument("--paper", choices=("A4", "A5"), help="이번 출력에 사용할 용지 크기")
    parser.add_argument("--kind", choices=("choice", "short"),
                        help="선택한 문항 중 객관식(choice) 또는 단답형(short)만 사용")
    parser.add_argument("--per-subject", type=int, metavar="N", help="선택한 과목마다 정확히 N문항씩 출제")
    parser.add_argument("--skip", type=int, metavar="N", help="선택과 섞기 후 앞에서 N문항 건너뛰기")
    parser.add_argument("--limit", type=int, metavar="N", help="건너뛴 뒤 남은 문항 중 앞에서 N문항만 사용")
    parser.add_argument("--shuffle-seed", type=int, metavar="N",
                        help="선택한 문항 순서를 정수 N으로 섞기. 같은 입력과 값으로 순서 재현")
    args = parser.parse_args()
    if args.per_subject is not None and (args.skip is not None or args.limit is not None or args.list_subjects):
        parser.error("--per-subject는 --skip, --limit, --list-subjects와 함께 쓸 수 없습니다.")
    if args.answer_key and (args.list_items or args.list_subjects or args.student):
        parser.error("--answer-key는 교사용 문서를 만들 때만 사용할 수 있습니다.")
    if args.paper is not None and (args.list_items or args.list_subjects):
        parser.error("--paper는 문서를 만들 때만 사용할 수 있습니다.")
    if args.list_subjects:
        if (args.out is not None or args.student or args.guarded or args.list_items
                or args.kind is not None or args.skip is not None or args.limit is not None or args.shuffle_seed is not None
                or args.items is not None or args.subject is not None or args.exclude_items is not None):
            parser.error("--list-subjects는 문항집 JSON만 지정하세요.")
        list_subjects(args.input)
        return
    skip = 0 if args.skip is None else args.skip
    if args.list_items:
        if args.out is not None or args.student or args.guarded:
            parser.error("--list-items는 출력 폴더, --student, --guarded와 함께 쓸 수 없습니다.")
        list_items(args.input, args.items, args.subject, args.exclude_items, args.shuffle_seed, args.limit, skip, args.kind, args.per_subject)
        return
    if args.out is None:
        parser.error("문서를 만들려면 출력 폴더를 지정하세요.")
    result = build(
        args.input, args.out, args.guarded,
        student=args.student, selection=args.items, subjects=args.subject, exclude=args.exclude_items,
        seed=args.shuffle_seed, limit=args.limit, skip=skip, kind=args.kind, paper=args.paper,
        answer_key=args.answer_key, per_subject=args.per_subject,
    )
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
