"""Real 16:9 maroon and navy .pptx deck generator using python-pptx."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

from app.common.schemas import DeckJSON, SlideItem

MAROON = RGBColor(0x80, 0x00, 0x00)
NAVY = RGBColor(0x1F, 0x2A, 0x5C)
PARCHMENT = RGBColor(0xED, 0xE6, 0xE3)
CHARCOAL = RGBColor(0x36, 0x38, 0x2E)
ALABASTER = RGBColor(0xDA, 0xDA, 0xD9)


def _logo_png_bytes() -> BytesIO:
    """Create a crisp minimal KLH monogram badge (maroon/navy/parchment) top-right."""
    img = Image.new("RGBA", (180, 72), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rectangle([2, 2, 177, 69], fill=(128, 0, 0, 255), outline=(237, 230, 227, 255), width=3)
    draw.rectangle([2, 54, 177, 69], fill=(31, 42, 92, 255))
    draw.text((26, 16), "KLH AI", fill=(237, 230, 227, 255))
    buf = BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


def _set_bg(slide, color: RGBColor) -> None:
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def _add_footer(slide, course_title: str, citation: str, slide_no: int, dark: bool = False) -> None:
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(6.95), Inches(13.333), Inches(0.55))
    bar.fill.solid()
    bar.fill.fore_color.rgb = NAVY if not dark else MAROON
    bar.line.fill.background()

    tb = slide.shapes.add_textbox(Inches(0.5), Inches(7.04), Inches(11.3), Inches(0.36))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = f"{course_title}" + (f"  |  {citation}" if citation else "")
    p.font.size = Pt(11)
    p.font.name = "Calibri"
    p.font.color.rgb = PARCHMENT

    num_tb = slide.shapes.add_textbox(Inches(12.0), Inches(7.04), Inches(0.85), Inches(0.36))
    np = num_tb.text_frame.paragraphs[0]
    np.alignment = PP_ALIGN.RIGHT
    np.text = str(slide_no)
    np.font.size = Pt(11)
    np.font.bold = True
    np.font.color.rgb = PARCHMENT


def _add_logo(slide) -> None:
    slide.shapes.add_picture(_logo_png_bytes(), Inches(11.55), Inches(0.28), width=Inches(1.25))


def _add_notes(slide, slide_data: SlideItem) -> None:
    notes_text = slide_data.speaker_notes.strip()
    if not notes_text and slide_data.bullets:
        notes_text = "\n\n".join(b.narration for b in slide_data.bullets if b.narration)
    if notes_text:
        notes_slide = slide.notes_slide
        notes_slide.notes_text_frame.text = notes_text


def _add_header_band(slide, title: str) -> None:
    band = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(1.1))
    band.fill.solid()
    band.fill.fore_color.rgb = NAVY
    band.line.fill.background()

    tb = slide.shapes.add_textbox(Inches(0.6), Inches(0.25), Inches(10.6), Inches(0.65))
    tf = tb.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = title
    p.font.size = Pt(28)
    p.font.bold = True
    p.font.name = "Calibri"
    p.font.color.rgb = PARCHMENT
    _add_logo(slide)


def build_pptx(deck: DeckJSON, output_path: Path) -> Path:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    for s in deck.slides:
        slide = prs.slides.add_slide(blank)

        if s.layout == "title":
            _set_bg(slide, MAROON)
            _add_logo(slide)
            tb = slide.shapes.add_textbox(Inches(0.8), Inches(2.1), Inches(11.5), Inches(1.8))
            tf = tb.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.text = s.title
            p.font.size = Pt(42)
            p.font.bold = True
            p.font.name = "Calibri"
            p.font.color.rgb = PARCHMENT

            st = slide.shapes.add_textbox(Inches(0.8), Inches(3.85), Inches(11.2), Inches(0.9))
            sp = st.text_frame.paragraphs[0]
            sp.text = s.subtitle or deck.course_title
            sp.font.size = Pt(22)
            sp.font.name = "Calibri"
            sp.font.color.rgb = ALABASTER

            meta = slide.shapes.add_textbox(Inches(0.8), Inches(4.7), Inches(10.0), Inches(0.5))
            mp = meta.text_frame.paragraphs[0]
            mp.text = f"Level: {deck.level.capitalize()}  |  Duration target: {deck.length_min} min"
            mp.font.size = Pt(15)
            mp.font.color.rgb = PARCHMENT

            notice_text = s.notice or deck.notice
            if notice_text:
                nbox = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(5.65), Inches(11.7), Inches(0.95))
                nbox.fill.solid()
                nbox.fill.fore_color.rgb = NAVY
                nbox.line.fill.background()
                ntb = slide.shapes.add_textbox(Inches(1.0), Inches(5.78), Inches(11.3), Inches(0.75))
                ntf = ntb.text_frame
                ntf.word_wrap = True
                np = ntf.paragraphs[0]
                np.text = f"Notice: {notice_text}"
                np.font.size = Pt(13)
                np.font.color.rgb = PARCHMENT

            _add_footer(slide, deck.course_title, s.citation_footer, s.slide_no, dark=True)

        elif s.layout == "objectives":
            _set_bg(slide, PARCHMENT)
            _add_header_band(slide, s.title)
            y = 1.65
            for idx, b in enumerate(s.bullets, start=1):
                box = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(y), Inches(11.7), Inches(1.15))
                box.fill.solid()
                box.fill.fore_color.rgb = ALABASTER
                box.line.color.rgb = NAVY
                box.line.width = Pt(1.25)

                tb = slide.shapes.add_textbox(Inches(1.15), Inches(y + 0.25), Inches(11.0), Inches(0.7))
                tf = tb.text_frame
                tf.word_wrap = True
                p = tf.paragraphs[0]
                p.text = f"{idx}.  {b.text}"
                p.font.size = Pt(21)
                p.font.color.rgb = CHARCOAL
                y += 1.4

            _add_footer(slide, deck.course_title, s.citation_footer, s.slide_no)

        elif s.layout in {"two_column", "worked_example"}:
            _set_bg(slide, PARCHMENT)
            _add_header_band(slide, s.title)
            left_hdr = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.65), Inches(1.45), Inches(5.75), Inches(0.55))
            left_hdr.fill.solid()
            left_hdr.fill.fore_color.rgb = MAROON
            left_hdr.line.fill.background()
            lt = left_hdr.text_frame.paragraphs[0]
            lt.text = f"  {s.left_label or 'Given'}"
            lt.font.size = Pt(17)
            lt.font.bold = True
            lt.font.color.rgb = PARCHMENT

            right_hdr = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(6.9), Inches(1.45), Inches(5.75), Inches(0.55))
            right_hdr.fill.solid()
            right_hdr.fill.fore_color.rgb = NAVY
            right_hdr.line.fill.background()
            rt = right_hdr.text_frame.paragraphs[0]
            rt.text = f"  {s.right_label or 'Steps and result'}"
            rt.font.size = Pt(17)
            rt.font.bold = True
            rt.font.color.rgb = PARCHMENT

            mid = max(1, (len(s.bullets) + 1) // 2)
            left_items = s.bullets[:mid]
            right_items = s.bullets[mid:]

            lbox = slide.shapes.add_textbox(Inches(0.75), Inches(2.2), Inches(5.55), Inches(4.3))
            ltf = lbox.text_frame
            ltf.word_wrap = True
            for i, b in enumerate(left_items):
                p = ltf.paragraphs[0] if i == 0 else ltf.add_paragraph()
                cite = f" [{b.source.file}, p.{b.source.page}]" if b.source else ""
                p.text = f"- {b.text}{cite}"
                p.font.size = Pt(19)
                p.font.color.rgb = CHARCOAL
                p.space_after = Pt(14)

            rbox = slide.shapes.add_textbox(Inches(7.0), Inches(2.2), Inches(5.55), Inches(4.3))
            rtf = rbox.text_frame
            rtf.word_wrap = True
            for i, b in enumerate(right_items):
                p = rtf.paragraphs[0] if i == 0 else rtf.add_paragraph()
                cite = f" [{b.source.file}, p.{b.source.page}]" if b.source else ""
                p.text = f"- {b.text}{cite}"
                p.font.size = Pt(19)
                p.font.color.rgb = CHARCOAL
                p.space_after = Pt(14)

            _add_footer(slide, deck.course_title, s.citation_footer, s.slide_no)

        elif s.layout == "summary":
            _set_bg(slide, PARCHMENT)
            _add_header_band(slide, s.title)
            tb = slide.shapes.add_textbox(Inches(0.8), Inches(1.55), Inches(11.6), Inches(3.2))
            tf = tb.text_frame
            tf.word_wrap = True
            for i, b in enumerate(s.bullets):
                p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                cite = f" [{b.source.file}, p.{b.source.page}]" if b.source else ""
                p.text = f"- {b.text}{cite}"
                p.font.size = Pt(21)
                p.font.color.rgb = CHARCOAL
                p.space_after = Pt(14)

            if s.check_question:
                qbox = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.8), Inches(5.05), Inches(11.7), Inches(1.45))
                qbox.fill.solid()
                qbox.fill.fore_color.rgb = MAROON
                qbox.line.fill.background()
                qtb = slide.shapes.add_textbox(Inches(1.1), Inches(5.25), Inches(11.1), Inches(1.1))
                qtf = qtb.text_frame
                qtf.word_wrap = True
                qp = qtf.paragraphs[0]
                qp.text = f"Check question: {s.check_question}"
                qp.font.size = Pt(20)
                qp.font.bold = True
                qp.font.color.rgb = PARCHMENT

            _add_footer(slide, deck.course_title, s.citation_footer, s.slide_no)

        else:
            # Standard content bullets layout
            _set_bg(slide, PARCHMENT)
            _add_header_band(slide, s.title)
            y = 1.65
            for b in s.bullets:
                tb = slide.shapes.add_textbox(Inches(0.85), Inches(y), Inches(11.5), Inches(0.95))
                tf = tb.text_frame
                tf.word_wrap = True
                p = tf.paragraphs[0]
                cite = f" [{b.source.file}, p.{b.source.page}]" if b.source else ""
                p.text = f"- {b.text}{cite}"
                p.font.size = Pt(22)
                p.font.color.rgb = CHARCOAL
                y += 1.2

            _add_footer(slide, deck.course_title, s.citation_footer, s.slide_no)

        _add_notes(slide, s)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))
    return output_path
