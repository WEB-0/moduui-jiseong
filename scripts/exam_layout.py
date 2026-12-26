"""Shared page plan. Physical sizes use mm, text metrics use pt."""

import json
import math
import re
import unicodedata
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image

PAPER = {"A5": (148, 210), "A4": (210, 297)}
LEFT, RIGHT, TOP, BOTTOM = 15, 15, 14, 12
PT = 25.4 / 72
DPI = 600
letters = "①②③④⑤"
# size pt, weight, sans, line percent (Hancom), space after pt, color, alignment
styles = {
    "strap": (8.6, True, True, 130, 5, "505964", "LEFT"),
    "head": (17, True, True, 137, 13, "101820", "LEFT"),
    "lead": (11, False, False, 153, 9, "101010", "LEFT"),
    "prompt": (11, True, False, 148, 9, "050505", "LEFT"),
    "note": (10.5, False, False, 143, 4, "1A1A1A", "LEFT"),
    "options": (11, False, False, 150, 3, "050505", "LEFT"),
    "choice": (10.5, False, False, 146, 3.5, "050505", "LEFT"),
    "eng": (11.5, False, False, 135, 4, "080808", "LEFT"),
    "key": (11, True, True, 142, 3, "142332", "LEFT"),
    "explain": (10.5, False, False, 149, 12, "111111", "LEFT"),
    "fig": (4, False, False, 100, 11, "000000", "CENTER"),
}


def runs(t, sans):
    for u in re.split(r"([−–—]+)", t):
        if not u:
            continue
        yield (
            u,
            (
                "Times New Roman"
                if u[0] in "−–—"
                else "NanumGothic"
                if sans
                else "NanumMyeongjo"
            ),
        )


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_json(path, limit=16 * 1024**2):
    path = Path(path)
    require(
        path.is_file() and path.stat().st_size <= limit,
        f"{path.name} 파일이 없거나 용량 초과",
    )

    def unique(pairs):
        d = {}
        for k, v in pairs:
            require(k not in d, f"중복 키 {k}")
            d[k] = v
        return d

    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def save_json(path, obj):
    path.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def text_field(v, field, limit=5000, lines=False):
    require(
        isinstance(v, str) and bool(v.strip()) and len(v) <= limit,
        f"{field}에는 1~{limit}자 문자열 필요",
    )
    require(
        not re.search(r"[\x00-\x09\x0b-\x1f\ud800-\udfff\ufffe\uffff]", v)
        and (lines or "\n" not in v),
        f"{field}에 허용하지 않는 줄바꿈이나 제어 문자",
    )
    return v


def only(d, keys, field):
    require(isinstance(d, dict), field + "은 객체여야 합니다")
    extra = set(d) - set(keys.split())
    require(not extra, f"{field}에 알 수 없는 키 {sorted(extra)}")


def load_exam(path):
    path = Path(path).resolve(strict=True)
    spec = read_json(path)
    only(spec, "title paper solutions items", "문항집")
    text_field(spec.setdefault("title", "수능형 실전 연습"), "title", 36)
    require(spec.setdefault("paper", "A5") in ("A4", "A5"), "paper는 A5 또는 A4")
    require(
        type(spec.setdefault("solutions", True)) is bool, "solutions는 true 또는 false"
    )
    items = spec.get("items")
    require(isinstance(items, list) and 1 <= len(items) <= 100, "items는 1~100문항")
    for i, q in enumerate(items, 1):
        prefix = f"{i}번 "
        only(
            q, "subject lead note ask choices answer why topic figure", prefix + "문항"
        )
        text_field(q.get("subject"), prefix + "subject", 32)
        text_field(q.get("ask"), prefix + "ask", 1000, True)
        for k in ["lead", "note", "why", "topic"]:
            if k in q or (k == "why" and spec["solutions"]):
                text_field(
                    q.get(k), prefix + k, 80 if k == "topic" else 5000, k != "topic"
                )
        if "choices" in q:
            ch = q["choices"]
            require(isinstance(ch, list) and len(ch) == 5, prefix + "choices는 다섯 개")
            seen = {}
            for label, t in zip(letters, ch):
                text_field(t, prefix + "선택지", 500)
                # 비교할 때만 공백과 보이지 않는 줄바꿈 기호를 지운다.
                # NFC는 분해된 한글을 합치면서 x²와 x2의 차이를 유지한다.
                visible = re.sub(r"[\s\u00ad\u200b\u2060\ufeff]", "", t)
                key = unicodedata.normalize("NFC", visible)
                require(key, prefix + f"빈 선택지 {label}")
                if key in seen:
                    raise ValueError(
                        prefix + f"중복 선택지 {seen[key]}, {label}"
                    )
                seen[key] = label
            if "answer" in q or spec["solutions"]:
                require(
                    type(q.get("answer")) is int and 1 <= q["answer"] <= 5,
                    prefix + "answer는 1~5 정수",
                )
        elif "answer" in q or spec["solutions"]:
            require(
                type(q.get("answer")) in (str, int),
                prefix + "단답 answer는 문자열 또는 정수",
            )
            text_field(str(q["answer"]), prefix + "answer", 80)
        if "figure" in q:
            f = q["figure"]
            if isinstance(f, str):
                p = (path.parent / f).resolve()
                require(
                    not Path(f).is_absolute()
                    and p.is_relative_to(path.parent)
                    and p.suffix.lower() == ".json",
                    prefix + "figure는 입력 폴더 내부 JSON 상대 경로만 허용",
                )
                f = q["figure"] = read_json(p, 1024**2)
            require(
                isinstance(f, dict) and "type" in f,
                prefix + "figure에는 그림 명세 또는 JSON 경로 필요",
            )
    require(
        len(json.dumps(spec, ensure_ascii=False, indent=2).encode()) < 16 * 1024**2,
        "그림 포함 명세가 16 MiB 초과",
    )
    return spec


def em(t):
    # Estimate advances rather than using the number of Unicode characters.
    def weight(c):
        if c in letters or unicodedata.east_asian_width(c) in "WF":
            return 1
        if c == " ":
            return 0.34
        if c in ".,;:!il|":
            return 0.31
        if c in "MW@" or not c.isascii():
            return 0.92
        if c.isupper():
            return 0.72
        return 0.57

    return sum(map(weight, t))


def height(rows, usable):
    total = 0
    for kind, t in rows:
        pt, bold, _, line, after, _, _ = styles[kind]
        if kind == "fig":
            total += after + 4
            continue
        indent = 16 if kind in ("eng", "choice") and t[0] in letters else 0
        width = (usable / PT - indent) * 0.95
        n = max(1, math.ceil(em(t) * pt * (1.035 if bold else 1) / width))
        total += n * pt * line / 83 + after
    return total * PT


def paragraphs(kind, s):
    return [(kind, t) for t in s.splitlines() if t.strip()]


def question(spec, q, i, usable):
    rows = [
        ("strap", spec["title"] + "     /     창작 문항"),
        ("head", f"{i:02}    {q['subject']}"),
    ]
    english = q["subject"].startswith("영어")
    rows += paragraphs("eng" if english else "lead", q.get("lead", ""))
    if "figure" in q:
        rows.append(("fig", f"Q{i:02}"))
    rows += paragraphs("note", q.get("note", ""))
    rows += paragraphs("prompt", q["ask"])
    if "choices" in q:
        opts = [f"{k}  {t}" for k, t in zip(letters, q["choices"])]
        row = "   ".join(opts)
        if em(row) * styles["options"][0] * PT <= usable * 0.82:
            rows.append(("options", row))
        else:
            rows.extend(("eng" if english else "choice", t) for t in opts)
    return rows


def answer_label(q):
    return letters[q["answer"] - 1] if "choices" in q else str(q["answer"])


def solution(q, i):
    title = f"{i:02}   {q['subject']}   {answer_label(q)}"
    if "topic" in q:
        title += "     " + q["topic"]
    return [("key", title)] + paragraphs("explain", q["why"])


def image_size(folder, key, usable, room):
    # Read the renderer's *final* physical size (also covers automatically sized tables).
    base = folder / "figures" / key
    svg = ET.parse(base.with_suffix(".svg")).getroot()
    sw, sh = (float(svg.attrib[k].removesuffix("pt")) * PT for k in ("width", "height"))
    png = base.with_suffix(".png")
    with Image.open(png) as im:
        px, py = im.size
        require(
            im.format == "PNG" and max(abs(d - DPI) for d in im.info["dpi"]) < 0.1,
            key + " PNG 해상도 오류",
        )
        im.verify()
    require(
        abs(px - sw / PT * DPI / 72) <= 0.501 and abs(py - sh / PT * DPI / 72) <= 0.501,
        key + " SVG와 PNG 크기가 다릅니다",
    )
    natural = round(sw, 7)
    w = min(natural, usable, room * px / py)
    require(
        w > 0 and w / natural >= 0.5,
        f"{key} 본문에 필요한 공간 부족. A4 또는 짧은 지문과 단순한 그림을 사용하세요.",
    )
    return {
        "source_width_mm": natural,
        "width_mm": w,
        "height_mm": w * py / px,
        "pixels": [px, py],
        "scale": w / natural,
        "ppi": px * 25.4 / w,
    }


def plan(spec, folder):
    pw, ph = PAPER[spec["paper"]]
    usable = pw - LEFT - RIGHT
    capacity = ph - TOP - BOTTOM
    pages = []
    figures = {}
    notes = []
    for i, q in enumerate(spec["items"], 1):
        pg = question(spec, q, i, usable)
        room = capacity - height(pg, usable) - 4
        require(
            room >= 0, f"{i}번 지문과 선택지가 깁니다. A4를 쓰거나 지문을 줄이세요."
        )
        if "figure" in q:
            key = f"Q{i:02}"
            meta = image_size(folder, key, usable, room)
            figures[key] = meta
            if meta["scale"] < 0.99999:
                notes.append(
                    f"{key} 본문에 맞춰 {meta['source_width_mm']:.2f} → {meta['width_mm']:.2f} mm. 글자 크기 확인"
                )
        pages.append(pg)
    if spec["solutions"]:
        cursor = 0
        while cursor < len(spec["items"]):
            start = cursor
            pg = [
                ("strap", spec["title"] + "     /     해설편"),
                ("head", f"정답과 해설    {start + 1:02} – 00"),
            ]
            for q in spec["items"][start : start + 4]:
                extra = solution(q, cursor + 1)
                if height(pg + extra, usable) > capacity - 5:
                    break
                pg += extra
                cursor += 1
            require(
                cursor > start,
                f"{start + 1}번 해설이 깁니다. A4를 쓰거나 해설을 줄이세요.",
            )
            pg[1] = ("head", f"정답과 해설    {start + 1:02} – {cursor:02}")
            pages.append(pg)
    return {"pages": pages, "figures": figures, "notes": notes}
