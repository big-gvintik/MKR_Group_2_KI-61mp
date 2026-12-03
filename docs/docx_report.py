"""Спільна бібліотека оформлення звітів (ДСТУ 3008:2015) і текстів до захисту.

Використання (див. example_make_report.py):
    from docx_report import Report, build_with_toc, Defense
    def build(r): r.title_page(...); r.toc_placeholder(); r.section = 1; r.heading("1 ..."); ...
    build_with_toc(build, "out/LR1_Group_2_KI-61mp.docx")   # робить .docx і .pdf зі змістом

Форматування однакове для всіх звітів: Times New Roman 14, інтервал 1,5, абзацний відступ 1,25 см,
поля 30/15/20/20 мм, нумерація сторінок угорі праворуч (титул без номера), заголовки розділів
великими напівжирними по центру, «Рисунок 3.1 – …» під рисунком по центру, «Таблиця 3.1 – …» над таблицею.
"""
import os, re, subprocess, tempfile, shutil
from docx import Document
from docx.shared import Pt, Cm, Mm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING, WD_TAB_ALIGNMENT, WD_TAB_LEADER, WD_BREAK
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.section import WD_SECTION
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

FONT = "Times New Roman"
MONO = "Courier New"
UNIVERSITY = [
    "МІНІСТЕРСТВО ОСВІТИ І НАУКИ УКРАЇНИ",
    "НАЦІОНАЛЬНИЙ ТЕХНІЧНИЙ УНІВЕРСИТЕТ УКРАЇНИ",
    "«КИЇВСЬКИЙ ПОЛІТЕХНІЧНИЙ ІНСТИТУТ",
    "імені ІГОРЯ СІКОРСЬКОГО»",
    "Навчально-науковий інститут прикладного системного аналізу",
    "Кафедра штучного інтелекту",
]
STUDENT = "Палашевський Ілля Тарасович"
GROUP = "КІ-61мп"
VARIANT = 17


def _set_font(run, name=FONT, size=14, bold=None, italic=None, color=None):
    run.font.name = name
    run.font.size = Pt(size)
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts"); rpr.append(rfonts)
    for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rfonts.set(qn(a), name)
    if bold is not None: run.bold = bold
    if italic is not None: run.italic = italic
    if color is not None: run.font.color.rgb = RGBColor(*color)


def _fmt(p, align=WD_ALIGN_PARAGRAPH.JUSTIFY, indent=1.25, spacing=1.5, before=0, after=0, keep_next=False):
    pf = p.paragraph_format
    pf.alignment = align
    pf.first_line_indent = Cm(indent) if indent else Cm(0)
    pf.line_spacing = spacing
    pf.space_before = Pt(before)
    pf.space_after = Pt(after)
    pf.keep_with_next = keep_next
    pf.widow_control = True


def add_rich(p, text, size=14, base_bold=False, base_italic=False):
    """**жирний**, *курсив*, `моноширинний` усередині абзацу."""
    for tok in re.split(r"(\*\*.+?\*\*|`[^`]+`|(?<!\*)\*[^*\s][^*]*?\*(?!\*))", text):
        if not tok:
            continue
        if tok.startswith("**") and tok.endswith("**"):
            _set_font(p.add_run(tok[2:-2]), size=size, bold=True, italic=base_italic)
        elif tok.startswith("`") and tok.endswith("`"):
            _set_font(p.add_run(tok[1:-1]), name=MONO, size=size - 2, bold=base_bold)
        elif tok.startswith("*") and tok.endswith("*") and len(tok) > 2:
            _set_font(p.add_run(tok[1:-1]), size=size, bold=base_bold, italic=True)
        else:
            _set_font(p.add_run(tok), size=size, bold=base_bold, italic=base_italic)


def _page_number_field(paragraph):
    run = paragraph.add_run()
    for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
        if kind:
            el = OxmlElement("w:fldChar"); el.set(qn("w:fldCharType"), kind); run._r.append(el)
        else:
            el = OxmlElement("w:instrText"); el.set(qn("xml:space"), "preserve"); el.text = text; run._r.append(el)
    _set_font(run)


def _cell_borders(table):
    tbl = table._tbl
    tblPr = tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for b in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{b}")
        el.set(qn("w:val"), "single"); el.set(qn("w:sz"), "4"); el.set(qn("w:space"), "0"); el.set(qn("w:color"), "000000")
        borders.append(el)
    tblPr.append(borders)


def _new_document():
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = FONT; st.font.size = Pt(14)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Mm(297), Mm(210)
    sec.left_margin, sec.right_margin = Mm(30), Mm(15)
    sec.top_margin, sec.bottom_margin = Mm(20), Mm(20)
    return doc


class Report:
    """Звіт до лабораторної роботи. Нумерація рисунків/таблиць – у межах розділу (self.section)."""

    def __init__(self, toc_pages=None):
        self.doc = _new_document()
        self.section = 0
        self._fig = {}
        self._tab = {}
        self.toc_entries = []          # (level, text)
        self.toc_pages = toc_pages or {}
        sec = self.doc.sections[0]
        sec.different_first_page_header_footer = True
        hp = sec.header.paragraphs[0]
        hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        _page_number_field(hp)

    # ---------- титул і зміст ----------
    def title_page(self, lab_no, topic, discipline, variant=VARIANT, student=STUDENT, group=GROUP, teacher="",
                   work_name="Лабораторна робота", year=2026):
        d = self.doc
        for line in UNIVERSITY:
            p = d.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.CENTER, 0)
            _set_font(p.add_run(line), bold=True)
        for _ in range(4):
            _fmt(d.add_paragraph(), indent=0)
        p = d.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.CENTER, 0)
        _set_font(p.add_run(f"{work_name} №{lab_no}" if lab_no else work_name), size=16, bold=True, italic=True)
        for line in (f"з дисципліни «{discipline}»", f"Тема: {topic}") + ((f"Варіант №{variant}",) if variant else ()):
            p = d.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.CENTER, 0)
            _set_font(p.add_run(line))
        team = isinstance(student, (list, tuple))
        for _ in range(2 if team else 4):
            _fmt(d.add_paragraph(), indent=0)
        if team:   # робота виконана командою: «Виконали:» і всі прізвища
            rows = [("Виконали:", True), (f"студенти І курсу магістратури, групи {group}", False)]
            rows += [(s, False) for s in student]
        else:
            rows = [("Виконав:", True), (f"студент І курсу магістратури, групи {group}", False), (student, False)]
        rows += [("Прийняв:", True), (teacher or "_______________________", False)]
        for text, bold in rows:
            p = d.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.LEFT, 0)
            p.paragraph_format.left_indent = Cm(9.5)
            _set_font(p.add_run(text), bold=bold)
        for _ in range(2):
            _fmt(d.add_paragraph(), indent=0)
        p = d.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.CENTER, 0)
        _set_font(p.add_run(f"Київ – {year}"))
        p.add_run().add_break(WD_BREAK.PAGE)

    def toc_placeholder(self):
        """Зміст: при першому проході номери сторінок невідомі, build_with_toc підставляє їх у другому."""
        self._toc_anchor = self.doc.add_paragraph()
        _fmt(self._toc_anchor, WD_ALIGN_PARAGRAPH.CENTER, 0, after=6)
        _set_font(self._toc_anchor.add_run("ЗМІСТ"), bold=True)
        self._toc_slot = []
        # місце під рядки змісту заповнюється у finalize()
        self._toc_marker = self.doc.add_paragraph()
        self._toc_marker.add_run().add_break(WD_BREAK.PAGE)

    def _toc_line(self, level, text, page):
        para = self._toc_marker.insert_paragraph_before()
        _fmt(para, WD_ALIGN_PARAGRAPH.LEFT, 0, spacing=1.0, after=3)
        para.paragraph_format.left_indent = Cm(0 if level == 1 else 1.0)
        width = Mm(210 - 30 - 15)
        para.paragraph_format.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        shown = text.upper() if level == 1 else text
        _set_font(para.add_run(f"{shown}\t{page if page is not None else ''}"))

    # ---------- текст ----------
    def heading(self, text, level=1, new_page=False):
        d = self.doc
        p = d.add_paragraph()
        if level == 1:
            _fmt(p, WD_ALIGN_PARAGRAPH.CENTER, 0, before=12, after=12, keep_next=True)
            p.paragraph_format.page_break_before = new_page
            _set_font(p.add_run(text.upper()), bold=True)
        else:
            _fmt(p, WD_ALIGN_PARAGRAPH.JUSTIFY, 1.25, before=6, after=6, keep_next=True)
            _set_font(p.add_run(text), bold=True)
        p.style = d.styles["Normal"]
        self.toc_entries.append((level, text))
        return p

    def unnumbered(self, text, new_page=False):
        """ВИСНОВКИ, ПЕРЕЛІК ДЖЕРЕЛ ПОСИЛАННЯ, ДОДАТОК – по центру без номера."""
        return self.heading(text, 1, new_page)

    def para(self, text, indent=1.25, align=WD_ALIGN_PARAGRAPH.JUSTIFY):
        p = self.doc.add_paragraph(); _fmt(p, align, indent)
        add_rich(p, text)
        return p

    def bullets(self, items, mark="–"):
        for it in items:
            self.para(f"{mark} {it}")

    def numbered(self, items, fmt="{i})"):
        for i, it in enumerate(items, 1):
            self.para(f"{fmt.format(i=i)} {it}")

    def formula(self, text, number=None):
        p = self.doc.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.CENTER, 0, before=3, after=3)
        _set_font(p.add_run(text), italic=True)
        if number is not None:
            _set_font(p.add_run(f"     ({number})"))
        return p

    def code(self, text, size=9):
        text = text if isinstance(text, str) else "".join(text)
        for line in text.rstrip("\n").split("\n"):
            p = self.doc.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.LEFT, 0, spacing=1.0)
            p.paragraph_format.left_indent = Cm(0.5)
            _set_font(p.add_run(line if line else " "), name=MONO, size=size)
        _fmt(self.doc.add_paragraph(), indent=0, spacing=1.0)

    # ---------- рисунки й таблиці ----------
    def figure(self, path, caption, width_cm=15.5):
        if not os.path.exists(path):
            raise FileNotFoundError(path)
        k = self._fig.get(self.section, 0) + 1; self._fig[self.section] = k
        p = self.doc.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.CENTER, 0, before=6, keep_next=True)
        p.add_run().add_picture(path, width=Cm(width_cm))
        c = self.doc.add_paragraph(); _fmt(c, WD_ALIGN_PARAGRAPH.CENTER, 0, after=6)
        _set_font(c.add_run(f"Рисунок {self.section}.{k} – {caption}"))
        return f"{self.section}.{k}"

    def next_fig(self):
        return f"{self.section}.{self._fig.get(self.section, 0) + 1}"

    def next_tab(self):
        return f"{self.section}.{self._tab.get(self.section, 0) + 1}"

    def table(self, headers, rows, caption, col_widths=None, size=12):
        k = self._tab.get(self.section, 0) + 1; self._tab[self.section] = k
        c = self.doc.add_paragraph(); _fmt(c, WD_ALIGN_PARAGRAPH.LEFT, 0, before=6, keep_next=True)
        _set_font(c.add_run(f"Таблиця {self.section}.{k} – {caption}"))
        t = self.doc.add_table(rows=1 + len(rows), cols=len(headers))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        _cell_borders(t)
        for j, h in enumerate(headers):
            cell = t.rows[0].cells[j]; cell.text = ""
            p = cell.paragraphs[0]; _fmt(p, WD_ALIGN_PARAGRAPH.CENTER, 0, spacing=1.0)
            _set_font(p.add_run(str(h)), size=size, bold=True)
        for i, row in enumerate(rows, 1):
            for j, v in enumerate(row):
                cell = t.rows[i].cells[j]; cell.text = ""
                p = cell.paragraphs[0]; _fmt(p, WD_ALIGN_PARAGRAPH.CENTER if j else WD_ALIGN_PARAGRAPH.LEFT, 0, spacing=1.0)
                add_rich(p, str(v), size=size)
        if col_widths:
            for row in t.rows:
                for j, w in enumerate(col_widths):
                    row.cells[j].width = Cm(w)
        _fmt(self.doc.add_paragraph(), indent=0, spacing=1.0)
        return f"{self.section}.{k}"

    def page_break(self):
        self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    # ---------- збирання ----------
    def finalize(self):
        if hasattr(self, "_toc_marker"):
            for level, text in self.toc_entries:
                self._toc_line(level, text, self.toc_pages.get(text))

    def save(self, path):
        self.finalize()
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.doc.save(path)


def docx_to_pdf(docx_path, out_dir=None):
    out_dir = out_dir or os.path.dirname(os.path.abspath(docx_path))
    with tempfile.TemporaryDirectory() as prof:
        exe = shutil.which("soffice") or r"C:\Program Files\LibreOffice\program\soffice.exe"
        prof_url = "file:///" + prof.replace("\\", "/")
        subprocess.run([exe, f"-env:UserInstallation={prof_url}", "--headless", "--convert-to", "pdf",
                        "--outdir", out_dir, docx_path], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=600)
    return os.path.join(out_dir, os.path.splitext(os.path.basename(docx_path))[0] + ".pdf")


def _find_pages(pdf_path, entries):
    import pymupdf
    doc = pymupdf.open(pdf_path)
    norm = lambda s: re.sub(r"\s+", " ", s).strip().upper()
    pages_text = [norm(p.get_text()) for p in doc]
    toc_idx = next((i for i, t in enumerate(pages_text) if t.startswith("ЗМІСТ") or " ЗМІСТ " in t[:40]), 1)
    found, start = {}, toc_idx + 1  # пропускаємо титул і зміст
    for level, text in entries:
        key = norm(text)[:60]
        for i in range(start, len(pages_text)):
            if key in pages_text[i]:
                found[text] = i + 1; start = i; break
    return found


def build_with_toc(build_fn, docx_path, make_pdf=True):
    """Два проходи: 1) зібрати й зконвертувати у PDF, знайти сторінки заголовків; 2) зібрати зі змістом."""
    tmpdir = tempfile.mkdtemp()
    r = Report(); build_fn(r)
    tmp_docx = os.path.join(tmpdir, os.path.basename(docx_path)); r.save(tmp_docx)
    pages = _find_pages(docx_to_pdf(tmp_docx, tmpdir), r.toc_entries)
    r2 = Report(toc_pages=pages); build_fn(r2); r2.save(docx_path)
    pdf = None
    if make_pdf:
        pdf = docx_to_pdf(docx_path)
        # перевірка: якщо зміст зсунув сторінки – ще один прохід
        pages2 = _find_pages(pdf, r2.toc_entries)
        if pages2 != pages:
            r3 = Report(toc_pages=pages2); build_fn(r3); r3.save(docx_path); pdf = docx_to_pdf(docx_path)
    shutil.rmtree(tmpdir, ignore_errors=True)
    return docx_path, pdf


class Defense:
    """Текст до захисту (Word): вступ, розділи за пунктами роботи з визначеннями й питаннями, контрольні питання."""

    def __init__(self, lab_no, topic, discipline, work_name="ЛАБОРАТОРНОЇ РОБОТИ", authors=None):
        self.doc = _new_document()
        sec = self.doc.sections[0]
        sec.left_margin = sec.right_margin = Mm(20)
        st = self.doc.styles["Normal"]; st.font.size = Pt(14)
        for text, size in ((f"ТЕКСТ ДЛЯ ЗАХИСТУ {work_name}" + (f" №{lab_no}" if lab_no else ""), 16), (f"«{topic}»", 14),
                           (f"Дисципліна «{discipline}». {', '.join(authors) if authors else STUDENT.rsplit(' ', 1)[0]}, "
                            f"{GROUP}", 12)):
            p = self.doc.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.CENTER, 0, spacing=1.15, after=4)
            _set_font(p.add_run(text), size=size, bold=size >= 14)

    def heading(self, text):
        h = self.doc.add_heading(level=1)
        _fmt(h, WD_ALIGN_PARAGRAPH.LEFT, 0, spacing=1.15, before=14, after=6, keep_next=True)
        _set_font(h.add_run(text.upper()), size=14, bold=True, color=(0x1F, 0x3A, 0x5F))
        return h

    def roles(self, rows):
        """Таблиця розподілу доповіді між виконавцями: [(доповідач, частини, слів), ...]."""
        self.subheading("Розподіл доповіді")
        t = self.doc.add_table(rows=1, cols=len(rows[0])); t.style = "Table Grid"
        for c, h in zip(t.rows[0].cells, ("Доповідач", "Що читає", "Обсяг")[:len(rows[0])]):
            c.text = ""; _set_font(c.paragraphs[0].add_run(h), size=12, bold=True)
        for row in rows:
            cells = t.add_row().cells
            for c, v in zip(cells, row):
                c.text = ""; _set_font(c.paragraphs[0].add_run(str(v)), size=12)

    def speaker(self, name, parts=""):
        """Початок блоку, який читає один доповідач: кольорова плашка з ім'ям."""
        p = self.doc.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.LEFT, 0, spacing=1.15, before=16, after=6, keep_next=True)
        pPr = p._p.get_or_add_pPr(); shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear"); shd.set(qn("w:color"), "auto"); shd.set(qn("w:fill"), "FCE4B6"); pPr.append(shd)
        _set_font(p.add_run(f"ЧИТАЄ: {name.upper()}"), size=14, bold=True, color=(0x7A, 0x3E, 0x00))
        if parts:
            _set_font(p.add_run(f"  ({parts})"), size=12, italic=True, color=(0x7A, 0x3E, 0x00))

    def subheading(self, text):
        p = self.doc.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.LEFT, 0, spacing=1.15, before=8, after=2, keep_next=True)
        _set_font(p.add_run(text), size=14, bold=True, italic=True)

    def say(self, text):
        """Текст, який зачитується вголос."""
        p = self.doc.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.JUSTIFY, 1.0, spacing=1.15, after=4)
        add_rich(p, text)

    def note(self, text):
        """Підказка для доповідача (курсивом): на що показати, який рисунок відкрити."""
        p = self.doc.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.LEFT, 0, spacing=1.15, after=4)
        add_rich(p, text, size=12, base_italic=True)

    def definitions(self, items):
        self.subheading("Основні визначення")
        for term, expl in items:
            p = self.doc.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.JUSTIFY, 0, spacing=1.15, after=2)
            p.paragraph_format.left_indent = Cm(0.6)
            _set_font(p.add_run(f"– {term}"), bold=True); add_rich(p, f" – {expl}")

    def questions(self, qa, title="Можливі запитання викладача"):
        self.subheading(title)
        for q, a in qa:
            p = self.doc.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.JUSTIFY, 0, spacing=1.15, before=4, after=0, keep_next=True)
            _set_font(p.add_run("Питання: "), bold=True); add_rich(p, q, base_bold=False)
            p = self.doc.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.JUSTIFY, 0, spacing=1.15, after=4)
            p.paragraph_format.left_indent = Cm(0.6)
            _set_font(p.add_run("Відповідь: "), bold=True, italic=True); add_rich(p, a)

    def control_questions(self, qa):
        self.heading("Відповіді на контрольні запитання")
        for i, (q, a) in enumerate(qa, 1):
            p = self.doc.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.JUSTIFY, 0, spacing=1.15, before=6, after=2, keep_next=True)
            _set_font(p.add_run(f"{i}. {q}"), bold=True)
            for part in a.split("\n"):
                p = self.doc.add_paragraph(); _fmt(p, WD_ALIGN_PARAGRAPH.JUSTIFY, 1.0, spacing=1.15, after=2)
                add_rich(p, part)

    def save(self, path):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self.doc.save(path)


def word_count(docx_path):
    d = Document(docx_path)
    return sum(len(p.text.split()) for p in d.paragraphs)
