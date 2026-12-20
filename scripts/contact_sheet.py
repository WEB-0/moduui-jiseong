"""PNG 모음. 인수 없이 실행하면 examples/out에서 전체·과목별 갤러리를 갱신한다."""

import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def sheet(paths, out, cols=3, heading="Suneung Figure"):
    if not paths:
        raise ValueError("미리 볼 PNG가 없습니다.")
    w, h = 510, 350
    font = ImageFont.load_default(size=18)
    image = Image.new("RGB", (cols * w + 18, ((len(paths) + cols - 1) // cols) * h + 93), "#f1f3f6")
    draw = ImageDraw.Draw(image)
    draw.text((24, 23), heading, fill="#173455", font=ImageFont.load_default(size=31))
    draw.text((cols * w - 8, 32), f"{len(paths)} FIGURES", anchor="ra", fill="#516278", font=font)
    for n, path in enumerate(paths):
        x = 18 + n % cols * w
        y = 75 + n // cols * h
        draw.rounded_rectangle((x, y, x + w - 16, y + h - 16), radius=12, fill="white")
        draw.text((x + 17, y + 12), f"{n + 1:02d}    {path.stem}", fill="#365576", font=font)
        with Image.open(path) as raw:
            thumb = raw.convert("RGB")
            thumb.thumbnail((w - 55, h - 78), Image.Resampling.LANCZOS)
            image.paste(thumb, (x + (w - 16 - thumb.width) // 2, y + 44 + (h - 74 - thumb.height) // 2))
    out.parent.mkdir(exist_ok=True, parents=True)
    image.save(out, optimize=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path, nargs="?")
    p.add_argument("out", type=Path, nargs="?")
    args = p.parse_args()
    if args.folder or args.out:
        if not args.folder or not args.out:
            p.error("입력 폴더와 출력 PNG를 함께 지정하세요.")
        sheet(sorted(f for f in args.folder.glob("*.png") if f.resolve() != args.out.resolve()), args.out)
        return
    base = Path(__file__).resolve().parents[1] / "examples"
    groups = {
        "math": ("math", "solid", "geom"),
        "science": ("phys", "chem", "bio", "earth", "sci"),
        "social": ("soc", "wgeo", "map", "hist", "eng", "econ"),
    }
    files = [base / "out" / f.with_suffix(".png").name for f in sorted(base.glob("*.json"))]
    sheet(files, base / "gallery.png", 4)
    for name, prefixes in groups.items():
        sheet(
            [f for f in files if f.stem.split("_")[0] in prefixes],
            base / f"gallery_{name}.png",
            heading="Suneung Figure   /   "
            + {"math": "Mathematics", "science": "Science", "social": "Social Studies & English"}[name],
        )


if __name__ == "__main__":
    main()
