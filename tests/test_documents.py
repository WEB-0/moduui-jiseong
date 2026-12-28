"""End-to-end tests for document generation. All output is temporary."""

import subprocess
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_exam import build, select_questions
from check_exam import package
from exam_layout import load_exam, plan, read_json, save_json


class DocumentTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.src = self.base / "문항 묶음.json"
        self.dst = self.base / "새 시험지"
        self.exam = read_json(ROOT / "examples/documents/sample.json")
        self.q = self.exam["items"][0]

    def run_build(self):
        save_json(self.src, self.exam)
        return build(self.src, self.dst)

    def rejection(self):
        with self.assertRaises(ValueError):
            self.run_build()
        self.assertFalse(self.dst.exists())

    def cli(self, *args):
        save_json(self.src, self.exam)
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts/build_exam.py"), str(self.src), *args],
            cwd=self.base, capture_output=True, text=True,
        )

    def test_paper_override_only_affects_generated_documents(self):
        self.exam["paper"] = "A5"
        for options in (["--list-items"], ["--list-subjects"]):
            self.assertNotEqual(self.cli(*options, "--paper", "A4").returncode, 0)
        self.assertNotEqual(self.cli(self.dst, "--paper", "A3").returncode, 0)
        self.assertFalse(self.dst.exists())
        result = self.cli(self.dst, "--student", "--paper", "A4")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("A4", result.stdout)
        self.assertEqual(read_json(self.src), self.exam)
        for name in ("exam.json", "report.json"):
            self.assertEqual(read_json(self.dst / name)["paper"], "A4")

    def test_kind_filters_before_paging_and_preserves_original_numbers(self):
        short = dict(self.q, answer="12")
        short.pop("choices")
        self.exam["items"] = [self.q, short, self.q, short]
        args = ["--items", "4,1-3", "--kind", "short"]
        preview = self.cli("--list-items", *args)
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual([line.split(".")[0] for line in preview.stdout.splitlines()], ["4", "2"])
        choice = self.cli("--list-items", "--kind", "choice", "--subject", self.q["subject"])
        self.assertEqual([line.split(".")[0] for line in choice.stdout.splitlines()], ["1", "3"])
        empty = self.cli(self.dst, "--items", "1,3", "--kind", "short")
        self.assertNotEqual(empty.returncode, 0)
        self.assertIn("요청한 유형", empty.stderr)
        self.assertFalse(self.dst.exists())
        self.assertNotEqual(self.cli("--list-subjects", "--kind", "short").returncode, 0)
        result = self.cli(self.dst, "--student", *args, "--skip", "1", "--limit", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(read_json(self.dst / "source_numbers.json"), [2])
        q = read_json(self.dst / "exam.json")["items"][0]
        self.assertNotIn("choices", q)
        self.assertNotIn("answer", q)

    def test_teacher_answer_key_follows_printed_order(self):
        short = dict(self.q, answer="007")
        short.pop("choices")
        self.exam["items"] = [dict(self.q, answer=4), self.q, short]
        result = self.cli(self.dst, "--answer-key", "--items", "2,3,1", "--skip", "1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.dst / "answer-key.txt").read_text(encoding="utf-8").splitlines(),
                         ["01번 (원본 3번)  007", "02번 (원본 1번)  ④"])
        self.assertEqual(read_json(self.dst / "source_numbers.json"), [3, 1])

    def test_answer_key_requires_teacher_output_and_explicit_request(self):
        for flags in (["--list-items"], ["--list-subjects"], [self.dst, "--student"]):
            self.assertNotEqual(self.cli(*flags, "--answer-key").returncode, 0)
        self.exam["solutions"] = False
        self.assertNotEqual(self.cli(self.dst, "--answer-key").returncode, 0)
        self.assertFalse(self.dst.exists())
        self.exam["solutions"] = True
        self.run_build()
        self.assertFalse((self.dst / "answer-key.txt").exists())

    def test_quiz_limit(self):
        self.exam["items"] = [dict(self.q, ask=f"질문 {i}") for i in range(1, 6)]
        flags = ["--exclude-items", "3", "--shuffle-seed", "42"]
        full = self.cli("--list-items", *flags).stdout.splitlines()
        short = self.cli("--list-items", *flags, "--limit", "2")
        self.assertEqual(short.stdout.splitlines(), full[:2])
        for n in ("0", "-1", "5"):
            self.assertNotEqual(self.cli(self.dst, *flags, "--limit", n).returncode, 0)
            self.assertFalse(self.dst.exists())
        result = self.cli(self.dst, *flags, "--limit", "2")
        self.assertEqual(result.returncode, 0, result.stderr)
        items = read_json(self.dst / "exam.json")["items"]
        self.assertEqual([q["ask"] for q in items], [x.split("] ")[1] for x in full[:2]])

    def test_equal_count_per_subject_matches_preview_and_source_numbers(self):
        names = ["수학", unicodedata.normalize("NFD", "수학"), "영어", "수학", "영어"]
        self.exam["items"] = [dict(self.q, subject=s, ask=f"질문 {i}") for i, s in enumerate(names, 1)]
        flags = ["--per-subject", "2"]
        ordered = self.cli("--list-items", *flags)
        self.assertEqual([line.split(".")[0] for line in ordered.stdout.splitlines()], ["1", "2", "3", "5"])
        flags += ["--shuffle-seed", "37"]
        preview = self.cli("--list-items", *flags)
        expected = [int(row.split(".")[0]) for row in preview.stdout.splitlines()]
        self.assertEqual(len(expected), 4)
        self.assertEqual(len({3, 5}.intersection(expected)), 2)
        result = self.cli(self.dst, "--student", *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(read_json(self.dst / "source_numbers.json"), expected)
        self.assertTrue(all("answer" not in q for q in read_json(self.dst / "exam.json")["items"]))

    def test_subject_shortfall_does_not_silently_drop_a_class(self):
        self.exam["items"] = [dict(self.q, subject="수학"),
                              {"subject": "영어", "ask": "one의 뜻은?", "answer": "하나", "why": "수 1이다."}]
        result = self.cli(self.dst, "--per-subject", "1", "--kind", "choice")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("영어 1문항", result.stderr)
        for args in [["0"], ["2"], ["1", "--limit", "1"], ["1", "--skip", "0"]]:
            self.assertNotEqual(self.cli(self.dst, "--per-subject", *args).returncode, 0)
        self.assertFalse(self.dst.exists())

    def test_next_quiz_uses_the_next_slice_of_the_same_shuffle(self):
        self.exam["items"] = [dict(self.q, ask=f"질문 {i}") for i in range(1, 7)]
        flags = ["--exclude-items", "2", "--shuffle-seed", "15"]
        full = self.cli("--list-items", *flags).stdout.splitlines()
        self.assertEqual(len(full), 5)
        first = self.cli("--list-items", *flags, "--limit", "2")
        second = self.cli("--list-items", *flags, "--skip", "2")
        self.assertEqual(first.stdout.splitlines() + second.stdout.splitlines(), full)
        for extra in (["--skip", "-1"], ["--skip", "5"], ["--skip", "3", "--limit", "3"]):
            with self.subTest(extra=extra):
                self.assertNotEqual(self.cli(self.dst, *flags, *extra).returncode, 0)
                self.assertFalse(self.dst.exists())
        self.assertNotEqual(self.cli("--list-subjects", "--skip", "0").returncode, 0)
        result = self.cli(self.dst, "--student", *flags, "--skip", "2", "--limit", "2")
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = [int(row.split(".")[0]) for row in full[2:4]]
        self.assertEqual(read_json(self.dst / "source_numbers.json"), expected)
        actual = read_json(self.dst / "exam.json")["items"]
        self.assertEqual([q["ask"] for q in actual], [f"질문 {i}" for i in expected])
        self.assertTrue(all("answer" not in q for q in actual))
        self.assertEqual(read_json(self.src), self.exam)

    def test_duplicate_questions_keep_their_source_numbers(self):
        self.exam["items"] = [dict(self.q) for _ in range(4)]
        result = self.cli(self.dst, "--items", "4,2,1", "--student")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(read_json(self.dst / "report.json")["source_numbers"], [4, 2, 1])

    def test_seeded_order(self):
        self.exam["items"] = [dict(self.q, ask=f"질문 {i}") for i in range(1, 6)]
        flags = ["--exclude-items", "3", "--shuffle-seed", "42"]
        preview = self.cli("--list-items", *flags)
        self.assertEqual(preview.returncode, 0, preview.stderr)
        order = [int(line.split(".")[0]) for line in preview.stdout.splitlines()]
        self.assertCountEqual(order, [1, 2, 4, 5])
        self.assertNotEqual(order, sorted(order))
        result = self.cli(self.dst, "--student", *flags)
        self.assertEqual(result.returncode, 0, result.stderr)
        items = read_json(self.dst / "exam.json")["items"]
        self.assertEqual([q["ask"] for q in items], [f"질문 {i}" for i in order])
        self.assertTrue(all("answer" not in q for q in items))
        self.assertEqual(read_json(self.src), self.exam)

    def test_exclude_items(self):
        self.exam["items"] = [dict(self.q, ask=f"질문 {i}") for i in range(1, 5)]
        preview = self.cli("--list-items", "--exclude-items", "２～３")
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertEqual(preview.stdout.splitlines(), ["1. [확률과 통계] 질문 1", "4. [확률과 통계] 질문 4"])
        for extra in [["1-4"], ["2,2"], ["5"], ["1", "--items", "2"], ["1", "--subject", "영어"]]:
            with self.subTest(extra=extra):
                self.assertNotEqual(self.cli(self.dst, "--exclude-items", *extra).returncode, 0)
                self.assertFalse(self.dst.exists())
        result = self.cli(self.dst, "--student", "--exclude-items", "2-3")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("OK 2문항", result.stdout)
        self.assertEqual(read_json(self.src), self.exam)

    def test_subject_index(self):
        self.exam["items"] = [
            dict(self.q, subject="수학"), dict(self.q, subject="영어"),
            dict(self.q, subject=unicodedata.normalize("NFD", "수학")),
        ]
        result = self.cli("--list-subjects")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["수학 (2문항)  1,3", "영어 (1문항)  2"])
        self.assertEqual(list(self.base.iterdir()), [self.src])
        for extra in [[self.dst], ["--student"], ["--guarded"], ["--items", "1"],
                      ["--subject", "영어"], ["--list-items"]]:
            with self.subTest(extra=extra):
                self.assertEqual(self.cli("--list-subjects", *extra).returncode, 2)
                self.assertFalse(self.dst.exists())

    def test_list_items(self):
        self.exam["items"] = [
            dict(self.q, ask="첫\n질문"),
            dict(self.q, subject="수학", ask="둘째 질문", why="비공개 해설"),
            dict(self.q, subject="수학", ask="셋째 질문"),
        ]
        for flags, expected in [
            ([], ["1. [확률과 통계] 첫 질문", "2. [수학] 둘째 질문", "3. [수학] 셋째 질문"]),
            (["--subject", "수학"], ["2. [수학] 둘째 질문", "3. [수학] 셋째 질문"]),
            (["--items", "3,1"], ["3. [수학] 셋째 질문", "1. [확률과 통계] 첫 질문"]),
        ]:
            with self.subTest(flags=flags):
                result = self.cli("--list-items", *flags)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines(), expected)
                self.assertEqual(list(self.base.iterdir()), [self.src])

    def test_list_items_errors(self):
        for flags in [[], ["--list-items", self.dst], ["--list-items", "--student"],
                      ["--list-items", "--guarded"], ["--list-items", "--items", "2"]]:
            with self.subTest(flags=flags):
                result = self.cli(*flags)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")
                self.assertFalse(self.dst.exists())

    def test_hwpx_title_space_style(self):
        self.run_build()
        with ZipFile(self.dst / "exam.hwpx") as z:
            root = ET.fromstring(z.read("Contents/section0.xml"))
        runs = [
            (node.get("charPrIDRef"), node.findtext("{*}t"))
            for node in root.find(".//{*}p").findall("{*}run")
        ]
        spaces = {style for style, value in runs if value and value.isspace()}
        words = {style for style, value in runs if value and not value.isspace()}
        self.assertTrue(spaces and words)
        self.assertTrue(spaces.isdisjoint(words))

    def test_guard_against_overwrite(self):
        self.dst.mkdir()
        p = self.dst / "exam.hwpx"
        p.write_bytes(b"keep")
        with self.assertRaises(ValueError):
            self.run_build()
        self.assertEqual(p.read_bytes(), b"keep")

    def test_relative_and_auto_table_width(self):
        fig = self.q.pop("figure")
        del fig["width_mm"]
        save_json(self.base / "표.json", fig)
        self.q["figure"] = "표.json"
        r = self.run_build()
        self.assertGreater(r["figures"]["Q01"]["width_mm"], 0)
        self.assertEqual(read_json(self.dst / "exam.json")["items"][0]["figure"], fig)

    def test_limit_width(self):
        self.q["figure"]["width_mm"] = 145
        r = self.run_build()
        self.assertEqual(r["figures"]["Q01"]["width_mm"], 118)
        self.assertTrue(r["notes"])
        self.assertAlmostEqual(r["hwpx"]["images"]["Q01"]["width_mm"], 118, 2)

    def test_limit_height(self):
        self.q["figure"]["height_mm"] = 132
        r = self.run_build()["figures"]["Q01"]
        self.assertLess(r["height_mm"], 132)
        self.assertAlmostEqual(
            r["width_mm"] / r["height_mm"], r["pixels"][0] / r["pixels"][1]
        )

    def test_a4_mixed_repeated(self):
        self.exam["paper"] = "A4"
        self.q["figure"]["width_mm"] = 151
        self.exam["items"] += [
            {
                "subject": "수학",
                "ask": "1 + 2의 값은?",
                "answer": 3,
                "why": "합은 3이다.",
            },
            self.q,
        ]
        r = self.run_build()
        self.assertEqual(r["planned_pages"], 4)
        for ext in ("hwpx", "docx"):
            self.assertEqual(list(r[ext]["images"]), ["Q01", "Q03"])
            self.assertAlmostEqual(r[ext]["images"]["Q03"]["width_mm"], 151, 2)

    def test_student_copy(self):
        self.exam["solutions"] = False
        self.q["why"] = "해설확인전용"
        r = self.run_build()
        self.assertEqual(r["planned_pages"], 1)
        self.assertNotIn("answer", read_json(self.dst / "exam.json")["items"][0])
        for ext in ("docx", "hwpx"):
            with ZipFile(self.dst / ("exam." + ext)) as z:
                self.assertFalse(
                    any("해설확인전용".encode() in z.read(n) for n in z.namelist())
                )

    def test_student_flag_preserves_teacher_source(self):
        self.exam["solutions"] = True
        self.exam["items"].append(
            {
                "subject": "국어",
                "ask": "주어진 문장의 서술어는?",
                "answer": "정답확인전용",
                "why": "풀이확인전용",
                "topic": "주제확인전용",
            }
        )
        save_json(self.src, self.exam)
        original = self.src.read_bytes()
        subprocess.run(
            [sys.executable, ROOT / "scripts/build_exam.py", self.src, self.dst, "--student"],
            capture_output=True,
            check=True,
        )
        self.assertEqual(self.src.read_bytes(), original)
        student = load_exam(self.dst / "exam.json")
        self.assertFalse(student["solutions"])
        for item in student["items"]:
            self.assertFalse({"answer", "why", "topic"}.intersection(item))
        report = read_json(self.dst / "report.json")
        self.assertEqual(report["planned_pages"], 2)
        for ext in ("hwpx", "docx"):
            self.assertIn("Q01", report[ext]["images"])
            with ZipFile(self.dst / ("exam." + ext)) as z:
                for name in z.namelist():
                    self.assertNotIn("확인전용".encode(), z.read(name))
        teacher = self.base / "교사용"
        self.assertEqual(build(self.src, teacher)["planned_pages"], 3)
        self.assertEqual(read_json(teacher / "exam.json"), self.exam)

    def test_selected_questions_reorder_pictures_and_solutions(self):
        self.exam["items"] += [
            {"subject": "수학", "ask": "2 + 2의 값은?", "answer": 4, "why": "합은 4다."},
            {"subject": "수학", "ask": "1 + 2의 값은?", "answer": 3, "why": "합은 3이다."},
            self.q,
        ]
        save_json(self.src, self.exam)
        report = build(self.src, self.dst, selection="3, 1 - 2")
        self.assertEqual(report["questions"], 3)
        self.assertEqual(list(report["figures"]), ["Q02"])
        spec = load_exam(self.dst / "exam.json")
        self.assertEqual(spec["items"], [self.exam["items"][i] for i in (2, 0, 1)])
        keys = [text for kind, text in plan(spec, self.dst)["pages"][-1] if kind == "key"]
        self.assertEqual([key.split()[:3] for key in keys], [
            ["01", "수학", "3"], ["02", "확률과", "통계"], ["03", "수학", "4"]
        ])
        self.assertIn("②", keys[1])
        for ext in ("docx", "hwpx"):
            self.assertEqual(list(report[ext]["images"]), ["Q02"])

    def test_pasted_question_ranges_keep_original_order(self):
        items = self.exam["items"] + [{"ask": str(n)} for n in range(2, 6)]
        for value in ("５，２～４", "5、2–4", "5, ２ ~ ４", "５,２－４", "5,2〜4"):
            with self.subTest(value=value):
                self.assertEqual(select_questions(items, value), [items[i] for i in (4, 1, 2, 3)])

    def test_reject_invalid_selection_before_writing(self):
        self.exam["items"].append(self.q)
        save_json(self.src, self.exam)
        for value in ("", "0", "3", "2-1", "1-3", "1,", "1,,2", "1-2,2", "A", "-1",
                      "２～１", "１，1", "１，，２", "１–３", "①", "1~~2", "1+2"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                build(self.src, self.dst, selection=value)
            self.assertFalse(self.dst.exists())

    def test_subjects_keep_source_order_and_match_hangul(self):
        self.exam["items"].extend([
            {"subject": "수학", "ask": "6 ÷ 2는?", "answer": 3, "why": "몫은 3이다."},
            {"subject": "영어", "ask": "one의 뜻은?", "answer": "하나", "why": "수 1을 뜻한다."},
            {"subject": "수학", "ask": "4 + 1은?", "answer": 5, "why": "합은 5다."},
        ])
        save_json(self.src, self.exam)
        selected = ["수학", unicodedata.normalize("NFD", "확률과 통계"), "수학"]
        report = build(self.src, self.dst, subjects=selected)
        expected = [self.exam["items"][i] for i in (0, 1, 3)]
        self.assertEqual(load_exam(self.dst / "exam.json")["items"], expected)
        for ext in ("docx", "hwpx"):
            self.assertEqual(list(report[ext]["images"]), ["Q01"])

        student = self.base / "학생용"
        subprocess.run(
            [sys.executable, ROOT / "scripts/build_exam.py", self.src, student,
             "--subject", "수학", "--subject", "확률과 통계", "--student"],
            check=True, capture_output=True,
        )
        actual = load_exam(student / "exam.json")["items"]
        self.assertEqual([q["ask"] for q in actual], [q["ask"] for q in expected])
        self.assertTrue(all("answer" not in item and "why" not in item for item in actual))
        self.assertEqual(read_json(self.src), self.exam)

    def test_subject_errors_leave_no_partial_exam(self):
        save_json(self.src, self.exam)
        for subjects in (["확률과 통계", "통계"], ["  "], []):
            with self.subTest(subjects=subjects), self.assertRaisesRegex(ValueError, "과목"):
                build(self.src, self.dst, subjects=subjects)
            self.assertFalse(self.dst.exists())
        with self.assertRaisesRegex(ValueError, "--items"):
            build(self.src, self.dst, selection="1", subjects=["확률과 통계"])
        self.assertFalse(self.dst.exists())

    def test_no_figure_and_short_answer(self):
        self.exam["items"] = [
            {
                "subject": "수학",
                "ask": "x − 4 = 3일 때\nx의 값은?",
                "answer": 7,
                "why": "양변에 4를 더한다.",
            }
        ]
        r = self.run_build()
        self.assertEqual(r["planned_pages"], 2)
        self.assertEqual(r["figures"], {})

    def test_bad_answer(self):
        for bad in (0, 6, True, 1.5):
            self.q["answer"] = bad
            self.rejection()

    def test_extra_key_and_long_text(self):
        self.q["width"] = 80
        self.rejection()
        del self.q["width"]
        self.q["lead"] = "긴 지문 " * 800
        self.rejection()

    def test_options(self):
        self.q["choices"] = ["A", "A", "B", "C", "D"]
        self.rejection()
        self.q["choices"].pop()
        self.rejection()

    def test_choices_reject_invisible_and_equivalent_text(self):
        for value in (
            unicodedata.normalize("NFD", "수학"),
            "수 학",
            "수\u200b학",
            "수\ufeff학",
            "수\u2060학",
            "수\u00ad학",
            "\ufeff",
            " \u200b ",
        ):
            with self.subTest(value=value):
                self.q["choices"] = ["수학", value, "과학", "음악", "역사"]
                save_json(self.src, self.exam)
                with self.assertRaisesRegex(ValueError, "1번 .*선택지"):
                    load_exam(self.src)

    def test_choice_comparison_preserves_math_and_original_text(self):
        choices = ["x2", "x²", "x₁", "x1", unicodedata.normalize("NFD", "없음")]
        self.q["choices"] = choices
        save_json(self.src, self.exam)
        self.assertEqual(load_exam(self.src)["items"][0]["choices"], choices)

    def test_outside_reference(self):
        self.q["figure"] = "../표.json"
        self.rejection()

    def test_strict_rollback(self):
        self.exam["items"].append(
            dict(self.q, figure=read_json(ROOT / "tests/cases/arrow_overlap.json"))
        )
        self.rejection()

    def test_corrupt_picture(self):
        self.run_build()
        spec = load_exam(self.src)
        layout = plan(spec, self.dst)
        (self.dst / "figures/Q01.png").write_bytes(b"damaged")
        for ext in ("docx", "hwpx"):
            with self.assertRaisesRegex(ValueError, "PNG"):
                package(ext, self.dst, spec, layout)

    def test_altered_size(self):
        self.run_build()
        spec = load_exam(self.src)
        layout = plan(spec, self.dst)
        for ext, entry, selector, attr in [
            ("hwpx", "Contents/section0.xml", ".//{*}pic/{*}sz", "width"),
            ("docx", "word/document.xml", ".//{*}inline/{*}extent", "cy"),
        ]:
            path = self.dst / ("exam." + ext)
            with ZipFile(path) as z:
                parts = {k: z.read(k) for k in z.namelist()}
            root = ET.fromstring(parts[entry])
            root.find(selector).set(attr, "10")
            parts[entry] = ET.tostring(root, encoding="utf-8")
            with ZipFile(path, "w") as z:
                for k, v in parts.items():
                    z.writestr(k, v)
            with self.assertRaisesRegex(ValueError, "크기|너비|높이"):
                package(ext, self.dst, spec, layout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
