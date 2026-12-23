"""Verify an exam folder against its page plan and optionally the native PDF exports."""

import argparse
import hashlib
import io
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from exam_layout import PAPER, PT, load_exam, plan, read_json, require

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def mm(node, k, unit):
    return int(node.attrib[k]) * unit


def near(x, y, tol, field):
    require(abs(x - y) <= tol, f"{field} {x:.5f} mm, 목표 {y:.5f} mm")


def package(ext, folder, spec, layout):
    h = ext == "hwpx"
    images = {}
    doc = folder / ("exam." + ext)
    unit = 25.4 / 7200 if h else 1 / 36000
    with ZipFile(doc) as z:
        require(z.testzip() is None, ext + " ZIP 오류")

        def xml(f):
            return ET.fromstring(z.read(f))

        if h:
            root = xml("Contents/section0.xml")
            links = {
                s.get("id"): s.get("href")
                for s in xml("Contents/content.hpf").findall(".//{*}item")
            }
            sh = root.find(".//{*}pagePr")
            dims = [mm(sh, k, unit) for k in ["width", "height"]]
        else:
            root = xml("word/document.xml")
            links = {
                s.get("Id"): "word/" + s.get("Target")
                for s in xml("word/_rels/document.xml.rels")
            }
            sh = root.find(".//{*}pgSz")
            dims = [mm(sh, W + k, 25.4 / 1440) for k in ["w", "h"]]
            require(not root.findall(".//{*}anchor"), ext + " 부동 개체 발견")
        for x, y in zip(dims, PAPER[spec["paper"]]):
            near(x, y, 0.02, ext + " 용지")
        paras = root.findall(".//{*}p")
        desired = [
            (i, j, kind, t)
            for i, page in enumerate(layout["pages"])
            for j, (kind, t) in enumerate(page)
        ]
        require(len(paras) == len(desired), ext + " 문단 수 불일치")
        for p, (i, j, kind, t) in zip(paras, desired):
            label = f"{ext} {i + 1}쪽 {j + 1}문단"
            if h:
                br = p.get("pageBreak") == "1"
            else:
                b = p.find(".//{*}pageBreakBefore")
                br = b is not None and b.get(W + "val", "1") not in (
                    "0",
                    "false",
                    "off",
                )
            require(br == bool(i and j == 0), label + " 쪽 나누기 오류")
            content = "".join(x.text or "" for x in p.findall(".//{*}t"))
            require(content == ("" if kind == "fig" else t), label + " 본문 불일치")
            pics = p.findall(".//{*}pic")
            require(len(pics) == int(kind == "fig"), label + " 그림 개수 오류")
            if not pics:
                continue
            pic = pics[0]
            if h:
                idx = pic.find(".//{*}img").get("binaryItemIDRef")
                s = pic.find("{*}sz")
                x, y = [mm(s, k, unit) for k in ("width", "height")]
                pos = pic.find("{*}pos")
                require(
                    pos.get("treatAsChar") == "1" and pos.get("horzAlign") == "CENTER",
                    label + " 글자처럼 취급/정렬 확인",
                )
                require(
                    s.get("widthRelTo") == s.get("heightRelTo") == "ABSOLUTE",
                    label + " 절대 크기 필요",
                )
            else:
                idx = pic.find(".//{*}blip").get(REL + "embed")
                s = p.find(".//{*}inline/{*}extent")
                require(
                    s is not None and p.find(".//{*}jc").get(W + "val") == "center",
                    label + " 줄 안 배치/정렬 확인",
                )
                x, y = [mm(s, k, unit) for k in ("cx", "cy")]
                transform = pic.find(".//{*}xfrm/{*}ext")
                require(
                    all(s.get(k) == transform.get(k) for k in ("cx", "cy")),
                    label + " 그림 크기 불일치",
                )
            meta = layout["figures"][t]
            near(x, meta["width_mm"], 0.005, label + " 너비")
            near(y, meta["height_mm"], 0.005, label + " 높이")
            b = z.read(links[idx])
            require(
                b == (folder / "figures" / (t + ".png")).read_bytes(),
                label + " PNG 원본 불일치",
            )
            images[t] = {
                "width_mm": x,
                "height_mm": y,
                "sha256": hashlib.sha256(b).hexdigest(),
            }
    return {
        "images": images,
        "paragraphs": len(paras),
        "text_match": True,
        "page_breaks": len(layout["pages"]) - 1,
    }


def flat(t):
    return "".join(t.split())


def pdfcheck(path, app, folder, spec, layout):
    import numpy as np
    import pymupdf as fitz
    from PIL import Image, ImageFilter

    results = []
    with fitz.open(path) as pdf:
        require(
            len(pdf) == len(layout["pages"]),
            f"{app} PDF 실제 {len(pdf)}쪽, 예상 {len(layout['pages'])}쪽",
        )
        for i, p in enumerate(pdf):
            key = f"Q{i + 1:02}"
            label = f"{app} {i + 1}쪽"
            for a, b in zip((p.rect.width, p.rect.height), PAPER[spec["paper"]]):
                near(a * PT, b, 0.5, label + " 용지")
            expect = flat("".join(t for k, t in layout["pages"][i] if k != "fig"))
            text = flat(p.get_text())
            glyphs = [(c[0], c[1]) for s in p.get_texttrace() for c in s["chars"]]
            require(
                all(g > 0 and c not in (0, 65533) for c, g in glyphs),
                label + " 누락 글리프",
            )
            require(text == expect, label + " 공백 제외 본문 불일치")
            row = {"page": i + 1, "chars": len(text), "missing_glyphs": 0}
            boxes = [fitz.Rect(k[:4]) for k in p.get_text("words")]
            require(all(p.rect.contains(b) for b in boxes), label + " 용지 밖 본문")
            imgs = p.get_image_info(xrefs=True)
            require(
                len(imgs) == int(key in layout["figures"]), label + " 그림 개수 불일치"
            )
            if imgs:
                info = imgs[0]
                r = fitz.Rect(info["bbox"])
                require(
                    p.rect.contains(r) and not any(b.intersects(r) for b in boxes),
                    label + " 그림과 본문 겹침 또는 잘림",
                )
                a, b, c, d, _, _ = info["transform"]
                require(a > 0 and d > 0 and b == c == 0, label + " 회전 또는 뒤집힘")
                target = layout["figures"][key]
                x, y = target["width_mm"], target["height_mm"]
                w, h = r.width * PT, r.height * PT
                near(w, x, 0.1, label + " 너비")
                near(h, y, 0.1, label + " 높이")
                ppi = min(info["width"] * 72 / r.width, info["height"] * 72 / r.height)
                require(ppi >= 450, label + " 유효 해상도 450ppi 미만")
                dims = (round(x * 300 / 25.4), round(y * 300 / 25.4))

                def gray(im, dims=dims):
                    return im.convert("L").resize(dims, Image.Resampling.LANCZOS)

                with (
                    Image.open(folder / "figures" / (key + ".png")) as src,
                    Image.open(
                        io.BytesIO(pdf.extract_image(info["xref"])["image"])
                    ) as im,
                ):
                    ref, obs = gray(src), gray(im)
                ra, oa = np.asarray(ref), np.asarray(obs)
                lost = int(
                    (
                        (ra < 130)
                        & (np.asarray(obs.filter(ImageFilter.MinFilter(3))) > 210)
                    ).sum()
                )
                corr = (
                    1.0
                    if np.array_equal(ra, oa)
                    else float(np.corrcoef(ra.ravel(), oa.ravel())[0, 1])
                )
                require(corr > 0.97 and lost == 0, label + " 그림 픽셀 불일치")
                row.update(
                    width_mm=w,
                    height_mm=h,
                    error_mm=max(abs(w - x), abs(h - y)),
                    min_ppi=ppi,
                    correlation=corr,
                    lost_dark_px=lost,
                )
            results.append(row)
    return {"pages": results, "text_match_excluding_whitespace": True}


def verify(folder, spec, layout):
    for i, q in enumerate(spec["items"], 1):
        if "figure" in q:
            require(
                read_json(folder / "figures" / f"Q{i:02}.json") == q["figure"],
                f"{i}번 그림 명세 변경",
            )
    return {
        "paper": spec["paper"],
        "questions": len(spec["items"]),
        "planned_pages": len(layout["pages"]),
        "figures": layout["figures"],
        "notes": layout["notes"],
        "hwpx": package("hwpx", folder, spec, layout),
        "docx": package("docx", folder, spec, layout),
        "pdf": {},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--hancom", type=Path, help="한글 PDF")
    parser.add_argument("--word", type=Path, help="Word PDF")
    args = parser.parse_args()
    folder = args.folder
    spec = load_exam(folder / "exam.json")
    layout = plan(spec, folder)
    report = verify(folder, spec, layout)
    mapping = folder / "source_numbers.json"
    if mapping.exists():
        numbers = read_json(mapping)
        require(isinstance(numbers, list) and len(numbers) == len(spec["items"])
                and all(type(n) is int and n > 0 for n in numbers)
                and len(set(numbers)) == len(numbers), "원본 문항 번호 목록 오류")
        report["source_numbers"] = numbers
    previous = read_json(folder / "report.json")
    require(report == previous, "생성 시 검사 기록과 일치하지 않습니다.")
    for app, path in [("hancom", args.hancom), ("word", args.word)]:
        if path:
            report["pdf"][app] = pdfcheck(path, app, folder, spec, layout)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001 - CLI reports dependency and file errors
        print("ERROR", str(e)[:500], file=sys.stderr)
        sys.exit(1)
