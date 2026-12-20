"""Write both editable formats from one page plan. No office application required."""

import io
import re
import zipfile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from exam_layout import BOTTOM, LEFT, PAPER, RIGHT, TOP, letters, runs, styles
from hwpx import HwpxDocument
from lxml import etree as et


def picture(folder, plan, key):
    d = plan["figures"][key]
    return folder / "figures" / (key + ".png"), d["width_mm"], d["height_mm"]


def hu(mm):
    return str(round(mm * 7200 / 25.4))


def word(spec, plan, folder):
    pw, ph = PAPER[spec["paper"]]
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Mm(pw)
    sec.page_height = Mm(ph)
    sec.left_margin = Mm(LEFT)
    sec.right_margin = Mm(RIGHT)
    sec.top_margin = Mm(TOP)
    sec.bottom_margin = Mm(BOTTOM)
    sec.header_distance = Mm(7)
    sec.footer_distance = Mm(7)
    doc.core_properties.title = spec["title"]
    doc.core_properties.author = "수능형 실전 연습"
    doc.core_properties.comments = ""
    opt = doc.settings.element
    for node in opt.xpath("./w:compat/w:compatSetting"):
        if node.get(qn("w:name")) == "compatibilityMode":
            node.set(qn("w:val"), "15")
    opt.append(OxmlElement("w:doNotAutoCompressPictures"))
    for nm in ["Heading 1", "Normal", "Heading 2"]:
        st = doc.styles[nm]
        st.font.name = "Times New Roman"
        st.font.size = Pt(11)
        st.font.color.rgb = RGBColor(0, 0, 0)
        st.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "NanumMyeongjo")
    for ix, pg in enumerate(plan["pages"]):
        for j, (kind, t) in enumerate(pg):
            pt, bold, sans, line, after, c, _align = styles[kind]
            p = doc.add_paragraph(
                style="Heading 1"
                if kind == "head"
                else "Heading 2"
                if kind == "key"
                else "Normal"
            )
            pf = p.paragraph_format
            pf.space_before = Pt(0)
            pf.space_after = Pt(after)
            pf.page_break_before = bool(ix and j == 0)
            pf.widow_control = False
            pf.keep_with_next = kind in ("strap", "head", "key")
            pf.line_spacing = 1.0 if kind == "fig" else line / 124
            p.alignment = (
                WD_ALIGN_PARAGRAPH.CENTER if kind == "fig" else WD_ALIGN_PARAGRAPH.LEFT
            )
            if kind in ("choice", "eng") and t[0] in letters:
                pf.left_indent = Pt(16)
                pf.first_line_indent = Pt(-16)
            if kind == "fig":
                path, w, h = picture(folder, plan, t)
                r = p.add_run()
                r.font.size = Pt(3)
                shape = r.add_picture(str(path), width=Mm(w), height=Mm(h))
                shape._inline.docPr.set(
                    "descr", spec["items"][ix]["subject"] + " 문항 자료"
                )
                continue
            for txt, fn in runs(t, sans):
                r = p.add_run(txt)
                r.font.name = "Arial" if sans else "Times New Roman"
                fonts = r._element.get_or_add_rPr().rFonts
                fonts.set(qn("w:eastAsia"), fn)
                if txt[0] in "−–":
                    fonts.set(qn("w:hAnsi"), "Times New Roman")
                r.font.bold = bold
                r.font.size = Pt(pt)
                r.font.color.rgb = RGBColor.from_string(c)
    doc.save(folder / "exam.docx")


def hancom(spec, plan, folder):
    pw, ph = PAPER[spec["paper"]]
    doc = HwpxDocument.new()
    for ix, pg in enumerate(plan["pages"]):
        for j, (kind, t) in enumerate(pg):
            pt, bold, sans, line, after, c, align = styles[kind]
            if kind == "fig":
                path, w, h = picture(folder, plan, t)
                doc.add_picture(
                    path.read_bytes(),
                    "png",
                    width_mm=w,
                    height_mm=h,
                    alignment="CENTER",
                )
                p = doc.paragraphs[-1]
            else:
                p = (
                    doc.paragraphs[0]
                    if ix == 0 and not j
                    else doc.add_paragraph(
                        "", include_run=False, inherit_style=False, para_pr_id_ref=0
                    )
                )
                # The macOS Hancom PDF exporter can map NanumGothic space to a dollar sign.
                # Isolate title spaces in the same font as normal body spaces.
                tokens = re.findall(r" +|[^ ]+", t) if sans else [t]
                for txt, fn in (
                    pair
                    for token in tokens
                    for pair in runs(token, sans and not token.isspace())
                ):
                    font = {"NanumMyeongjo": "나눔명조", "NanumGothic": "나눔고딕"}.get(
                        fn, fn
                    )
                    if kind == "eng" and not txt.startswith(tuple(letters)):
                        font = "Times New Roman"
                    p.add_run(txt, size=pt, font=font, bold=bold, color="#" + c)
            p.page_break = bool(ix and j == 0)
            p.alignment = align
            p.spacing_before_pt = 0
            p.spacing_after_pt = after
            p.line_spacing = line
            if kind in ("choice", "eng") and t[0] in letters:
                p.first_line_indent_mm = -5.4
    raw = io.BytesIO()
    doc.save(raw, format="hwpx")
    with zipfile.ZipFile(raw) as z, zipfile.ZipFile(folder / "exam.hwpx", "w") as out:
        for part in z.infolist():
            b = z.read(part)
            if part.filename == "Contents/section0.xml":
                root = et.fromstring(b)
                pp = root.find(".//{*}pagePr")
                pp.set("width", hu(pw))
                pp.set("height", hu(ph))
                mm = pp.find("{*}margin")
                for k, v in [
                    ("top", TOP),
                    ("bottom", BOTTOM),
                    ("left", LEFT),
                    ("right", RIGHT),
                    ("header", 0),
                    ("footer", 0),
                ]:
                    mm.set(k, hu(v))
                for seg in root.findall(".//{*}linesegarray"):
                    seg.getparent().remove(seg)
                b = et.tostring(
                    root, encoding="UTF-8", xml_declaration=True, standalone=True
                )
            if part.filename == "Preview/PrvText.txt":
                b = (
                    "\r\n".join(
                        t
                        for pg in plan["pages"][: min(2, len(spec["items"]))]
                        for k, t in pg
                        if k != "fig"
                    )
                ).encode("utf-8")
            if part.filename == "Preview/PrvImage.png" and "Q01" in plan["figures"]:
                # The file browser preview shows the first question's figure, never an answer.
                b = picture(folder, plan, "Q01")[0].read_bytes()
            out.writestr(part, b)
