#!/usr/bin/env python3
"""Render the exact FAX pages: A4, 200 dpi, black-and-white, cover sheet first.

FAX is a bilevel image at about 200 dpi ("fine"), so every page is drawn or
rasterised to A4 at :data:`DPI`, thresholded to pure black/white (no grey
that a FAX machine would dither into noise) and written as one PDF. Text is
set at :data:`MIN_FONT_PT` (10.5 pt) or larger with a Japanese font when the
text needs one. What :func:`render_document` returns is what every backend sends.

Needs Pillow (``scitex-notification[documents]``); PDF documents are rasterised
with ``pdftoppm`` (poppler-utils).
"""

from __future__ import annotations

import functools
import hashlib
import io
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional, Sequence, Union

from ._numbers import FaxNumber
from ._types import CoverSheet, DocumentError

__all__ = [
    "A4_MM",
    "DPI",
    "MAX_PAGES",
    "MIN_FONT_PT",
    "RenderedDocument",
    "find_japanese_font",
    "load_document_pages",
    "render_document",
]

DPI = 200
A4_MM = (210.0, 297.0)
MIN_FONT_PT = 10.5
MAX_PAGES = 50
_MARGIN_MM = 15.0
_THRESHOLD = 160
_JP_FONTS = (
    "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf",
    "/usr/share/fonts/truetype/fonts-japanese-gothic.ttf",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/google-noto-cjk/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc",
    "C:/Windows/Fonts/msgothic.ttc",
)
_NO_LINE_START = set("、。，．・：；？！）」』】〕ー々ゝゞぁぃぅぇぉっゃゅょ,.;:!?)]}")


def _image():
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:  # pragma: no cover - depends on the install
        raise DocumentError(
            "rendering FAX pages needs Pillow: pip install scitex-notification[documents]"
        ) from exc
    return Image, ImageDraw, ImageFont


def _px(mm: float) -> int:
    return round(mm / 25.4 * DPI)


def _pt(pt: float) -> int:
    return round(pt / 72 * DPI)


PAGE_PX = (_px(A4_MM[0]), _px(A4_MM[1]))


@functools.lru_cache(maxsize=1)
def find_japanese_font() -> Optional[str]:
    """Path of a Japanese font: ``$SCITEX_NOTIFICATION_FAX_FONT``, then known ones."""
    explicit = os.environ.get("SCITEX_NOTIFICATION_FAX_FONT")
    if explicit and explicit.lower() == "none":
        return None  # Latin-only rendering, e.g. on a host without CJK fonts
    if explicit:
        if not Path(explicit).is_file():
            raise DocumentError(
                f"SCITEX_NOTIFICATION_FAX_FONT: {explicit} is not a file"
            )
        return explicit
    for path in _JP_FONTS:
        if Path(path).is_file():
            return path
    if shutil.which("fc-list"):
        out = subprocess.run(
            ["fc-list", ":lang=ja", "file"], capture_output=True, text=True, timeout=10
        ).stdout
        files = sorted(line.split(":")[0].strip() for line in out.splitlines())
        files = [f for f in files if f.endswith((".ttf", ".otf", ".ttc"))]
        if files:
            return files[0]
    return None


def _needs_cjk(text: str) -> bool:
    return any(ord(ch) > 0x24F for ch in text)


def _font(pt: float, text: str):
    _, _, ImageFont = _image()
    if pt < MIN_FONT_PT:
        raise DocumentError(
            f"font size {pt}pt is below the FAX minimum {MIN_FONT_PT}pt"
        )
    path = find_japanese_font()
    if path:
        return ImageFont.truetype(path, _pt(pt))
    if _needs_cjk(text):
        raise DocumentError(
            "the text needs a Japanese font and none was found; install one "
            "(e.g. fonts-ipafont-gothic) or set SCITEX_NOTIFICATION_FAX_FONT"
        )
    try:
        return ImageFont.truetype("DejaVuSans.ttf", _pt(pt))
    except OSError:
        return ImageFont.load_default(size=_pt(pt))


_TOKEN = re.compile(r"[!-~\u00a0-\u024f]+\s*|\s+|\S")


def _tokens(line: str) -> list[str]:
    """Latin words keep their trailing space; every CJK character stands alone."""
    return _TOKEN.findall(line)


def _wrap(text: str, font, width: int) -> list[str]:
    lines: list[str] = []
    for paragraph in text.replace("\r\n", "\n").split("\n"):
        current = ""
        for token in _tokens(paragraph.expandtabs(4)):
            trial = current + token
            if font.getlength(trial.rstrip()) <= width or not current.strip():
                current = trial
            elif token[0] in _NO_LINE_START:
                current = trial  # keep closing punctuation on its line
            else:
                lines.append(current.rstrip())
                current = token.lstrip()
            while font.getlength(current.rstrip()) > width and len(current) > 1:
                cut = len(current) - 1
                while cut > 1 and font.getlength(current[:cut]) > width:
                    cut -= 1
                lines.append(current[:cut])
                current = current[cut:]
        lines.append(current.rstrip())
    return lines


def _blank():
    Image, ImageDraw, _ = _image()
    page = Image.new("L", PAGE_PX, 255)
    return page, ImageDraw.Draw(page)


def _text_pages(text: str, pt: float) -> list:
    font = _font(pt, text)
    line_h = round(_pt(pt) * 1.5)
    left, top = _px(_MARGIN_MM), _px(_MARGIN_MM)
    usable = PAGE_PX[1] - 2 * top - _pt(MIN_FONT_PT) * 2
    per_page = max(1, usable // line_h)
    lines = _wrap(text, font, PAGE_PX[0] - 2 * left)
    pages = []
    for start in range(0, len(lines), per_page):
        page, draw = _blank()
        for i, line in enumerate(lines[start : start + per_page]):
            draw.text((left, top + i * line_h), line, fill=0, font=font)
        pages.append(page)
    return pages


def _rasterise_pdf(path: Path, dpi: int = DPI) -> list:
    Image, _, _ = _image()
    if not shutil.which("pdftoppm"):
        raise DocumentError("PDF pages need pdftoppm (poppler-utils) to be installed")
    with tempfile.TemporaryDirectory(prefix="scitex-fax-") as tmp:
        proc = subprocess.run(
            ["pdftoppm", "-r", str(dpi), "-gray", "-png", "-l", str(MAX_PAGES + 1),
             str(path), str(Path(tmp) / "p")],
            capture_output=True, timeout=120,
        )  # fmt: skip
        if proc.returncode != 0:
            raise DocumentError(f"{path.name}: pdftoppm failed (rc={proc.returncode})")
        pages = []
        for png in sorted(Path(tmp).glob("p-*.png")):
            with Image.open(png) as img:
                pages.append(img.convert("L"))
    return pages


def load_document_pages(path: Union[str, Path], dpi: Optional[int] = None) -> list:
    """Greyscale pages of a PDF, TIFF (multi-page), PNG or JPEG file.

    Non-square FAX TIFFs (e.g. 204x98 dpi "standard") are stretched to
    square pixels, so the page keeps its proportions.
    """
    Image, _, _ = _image()
    path = Path(path)
    head = path.read_bytes()[:8]
    if head.startswith(b"%PDF-"):
        return _rasterise_pdf(path, dpi or DPI)
    pages = []
    try:
        with Image.open(path) as img:
            for index in range(getattr(img, "n_frames", 1)):
                img.seek(index)
                page = img.convert("L")
                xdpi, ydpi = (img.info.get("dpi") or (0, 0))[:2]
                if xdpi and ydpi and abs(xdpi - ydpi) > 1:
                    page = page.resize(
                        (page.width, round(page.height * xdpi / ydpi)),
                        Image.Resampling.LANCZOS,
                    )
                pages.append(page)
    except (OSError, ValueError) as exc:
        raise DocumentError(f"{path.name}: not a PDF or an image file ({exc})") from exc
    return pages


def _fit_a4(page):
    Image, _, _ = _image()
    if page.size == PAGE_PX:
        return page
    margin = _px(5)
    box = (PAGE_PX[0] - 2 * margin, PAGE_PX[1] - 2 * margin)
    scale = min(box[0] / page.width, box[1] / page.height)
    resized = page.resize(
        (max(1, round(page.width * scale)), max(1, round(page.height * scale))),
        Image.Resampling.LANCZOS,
    )
    canvas, _ = _blank()
    canvas.paste(resized, ((PAGE_PX[0] - resized.width) // 2, margin))
    return canvas


def _cover_page(
    cover: CoverSheet, to: Union[FaxNumber, str], total: int, when: str, pt: float
):
    is_fax = isinstance(to, FaxNumber)
    fields = [
        ("宛先 To", cover.to_name),
        (
            "FAX" if is_fax else "宛先アドレス Address",
            (f"{to.raw} ({to.e164})" if to.raw != to.e164 else to.e164)
            if is_fax
            else str(to),
        ),
        ("送信者 From", cover.from_name),
        ("送信元FAX From FAX", cover.from_number),
        ("連絡先 Contact", cover.from_email),
        ("日付 Date", when),
        ("枚数 Pages", f"{total}（送付状を含む / incl. cover）"),
        ("件名 Subject", cover.subject),
    ]
    # The bilingual labels are ours: without a Japanese font they fall back to
    # English. Only the caller's own values can require one (then _font fails
    # loud, naming the fix).
    if not find_japanese_font():
        fields = [(label.split(" ", 1)[-1], value) for label, value in fields]
        fields[6] = ("Pages", f"{total} (incl. cover)")
    all_text = "".join(value for _, value in fields) + cover.message
    kind = "FAX" if is_fax else "送付状" if find_japanese_font() else "Cover"
    title = ("FAX 送付状" if is_fax else kind) if find_japanese_font() else kind
    page, draw = _blank()
    left, y = _px(_MARGIN_MM), _px(_MARGIN_MM)
    draw.text((left, y), title, fill=0, font=_font(28, title))
    y += _pt(28) * 2
    draw.line((left, y, PAGE_PX[0] - left, y), fill=0, width=4)
    y += _pt(pt)
    font = _font(pt, all_text)
    value_x = left + _px(55)
    for label, value in fields:
        if not value:
            continue
        draw.text((left, y), label, fill=0, font=font)
        for line in _wrap(value, font, PAGE_PX[0] - left - value_x):
            draw.text((value_x, y), line, fill=0, font=font)
            y += round(_pt(pt) * 1.6)
    if cover.message:
        y += _pt(pt)
        draw.line((left, y, PAGE_PX[0] - left, y), fill=0, width=2)
        y += _pt(pt)
        for line in _wrap(cover.message, font, PAGE_PX[0] - 2 * left):
            draw.text((left, y), line, fill=0, font=font)
            y += round(_pt(pt) * 1.5)
    return page


def _footer(page, number: int, total: int, job_id: str):
    _, ImageDraw, _ = _image()
    text = f"{job_id}   {number}/{total}"
    font = _font(MIN_FONT_PT, text)
    width = font.getlength(text)
    y = PAGE_PX[1] - _px(_MARGIN_MM / 2) - _pt(MIN_FONT_PT)
    ImageDraw.Draw(page).text(
        (PAGE_PX[0] - _px(_MARGIN_MM) - width, y), text, fill=0, font=font
    )
    return page


def _bilevel(page):
    return page.point(lambda p: 255 if p > _THRESHOLD else 0, mode="1")


@dataclass(frozen=True)
class RenderedDocument:
    """The exact pages to send: a PDF and its hash."""

    pdf: bytes = field(repr=False)
    pages: int
    sha256: str
    has_cover: bool


def render_document(
    to: Union[FaxNumber, str],
    documents: Sequence[Union[str, Path]] = (),
    *,
    text: Optional[str] = None,
    cover: Optional[CoverSheet] = None,
    job_id: str = "",
    font_pt: float = 12.0,
    when: Optional[datetime] = None,
    bilevel: bool = True,
) -> RenderedDocument:
    """Render cover (unless ``cover`` is None) + ``text`` + ``documents`` to a PDF."""
    Image, _, _ = _image()
    body = []
    if text:
        body += _text_pages(text, font_pt)
    for document in documents:
        path = Path(document)
        if not path.is_file():
            raise DocumentError(f"document not found: {path}")
        body += [_fit_a4(p) for p in load_document_pages(path)]
    if not body:
        raise DocumentError("nothing to send: give documents and/or text")
    total = len(body) + (1 if cover else 0)
    if total > MAX_PAGES:
        raise DocumentError(f"{total} pages exceed the limit of {MAX_PAGES}")
    stamp = (when or datetime.now().astimezone()).strftime("%Y-%m-%d %H:%M %Z").strip()
    pages = ([_cover_page(cover, to, total, stamp, font_pt)] if cover else []) + body
    final = [_footer(p, i, total, job_id) for i, p in enumerate(pages, 1)]
    if bilevel:
        final = [_bilevel(p) for p in final]
    out = io.BytesIO()
    final[0].save(out, format="PDF", save_all=True, append_images=final[1:],
                  resolution=float(DPI))  # fmt: skip
    pdf = out.getvalue()
    return RenderedDocument(
        pdf=pdf,
        pages=total,
        sha256=hashlib.sha256(pdf).hexdigest(),
        has_cover=cover is not None,
    )


# EOF
