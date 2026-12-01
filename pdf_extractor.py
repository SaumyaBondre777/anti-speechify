"""
pdf_extractor.py - Stage 1 of the audiobook pipeline

Reads a PDF and returns clean, structured text for the speech stage.
  * Digital pages: text and layout are read directly (fast, exact)
  * Scanned pages: rendered and read with OCR (Tesseract)
  * Headers, footers and page numbers are detected and removed
  * The chapter outline (bookmarks) is extracted when the PDF has one

Install Python packages:
    pip install pymupdf pytesseract pillow

OCR also needs the Tesseract program (a system install, not pip):
    Windows: https://github.com/UB-Mannheim/tesseract/wiki
    Linux:   sudo apt install tesseract-ocr
    macOS:   brew install tesseract
Without Tesseract, digital PDFs still work. Scanned pages raise an error.

Run this file to execute the self-tests:
    python pdf_extractor.py
Run it with a PDF to print a summary of that file:
    python pdf_extractor.py mybook.pdf
"""

import os
import re
import sys
import tempfile
from dataclasses import asdict, dataclass, field

try:
    import fitz  # PyMuPDF
except ImportError:
    fitz = None


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------

class PdfExtractorError(Exception):
    """Base class for every error raised by this module."""


class FileError(PdfExtractorError):
    """The path is missing, empty, unreadable, or not a PDF."""


class DependencyError(PdfExtractorError):
    """A required Python package is missing."""


class PdfReadError(PdfExtractorError):
    """The PDF is corrupted, password protected, or has no readable pages."""


class OcrError(PdfExtractorError):
    """OCR is needed but cannot run, or Tesseract failed."""


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class Block:
    text: str
    bbox: tuple                 # (x0, y0, x1, y1) in PDF points
    font_size: float
    bold: bool = False
    source: str = "text"        # "text" (digital) or "ocr"
    confidence: float = 100.0   # OCR confidence 0-100, always 100 for digital text


@dataclass
class Page:
    number: int                 # 1-based
    width: float
    height: float
    method: str                 # "text", "ocr", "empty", "skipped", or "failed"
    blocks: list = field(default_factory=list)
    removed: list = field(default_factory=list)   # (reason, text) pairs
    warnings: list = field(default_factory=list)


@dataclass
class Document:
    path: str
    page_count: int
    outline: list = field(default_factory=list)   # (level, title, page_number)
    pages: list = field(default_factory=list)
    warnings: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def validate_pdf_file(path):
    """Raises FileError with a specific reason if the path cannot be a PDF."""
    if not isinstance(path, str) or not path.strip():
        raise FileError("No file path was given.")
    if not os.path.exists(path):
        raise FileError(f"File not found: {path}")
    if not os.path.isfile(path):
        raise FileError(f"Path is a folder, not a file: {path}")
    if os.path.getsize(path) == 0:
        raise FileError(f"File is empty: {path}")
    try:
        with open(path, "rb") as f:
            head = f.read(5)
    except OSError as e:
        raise FileError(f"Cannot read file: {e}") from e
    if head != b"%PDF-":
        raise FileError("File does not start with the PDF signature. It is not a PDF or it is corrupted.")


def _ocr_status():
    """Returns (available, reason). Checks the Python packages and the Tesseract program."""
    try:
        import pytesseract
        from PIL import Image  # noqa: F401
    except ImportError:
        return False, "pip install pytesseract pillow"
    try:
        pytesseract.get_tesseract_version()
    except Exception:
        return False, "the Tesseract program is not installed or not on PATH"
    return True, "ok"


def _join_lines(lines):
    """Joins text lines into one paragraph and repairs words hyphenated at line ends."""
    text = ""
    for line in lines:
        if not text:
            text = line
        elif text.endswith("-"):
            text = text[:-1] + line if line[:1].islower() else text + line
        else:
            text += " " + line
    return re.sub(r"\s+", " ", text).strip()


_ROMAN = re.compile(
    r"^(?=[ivxlcdm]+$)m{0,4}(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})$",
    re.IGNORECASE,
)
_NUMBER_PATTERNS = [
    re.compile(r"^\d{1,4}$"),                                          # 12
    re.compile(r"^(page\s+)?\d{1,4}(\s*(of|/)\s*\d{1,4})?$", re.I),    # Page 4 of 90, 3/10
    re.compile(r"^[-\u2013\u2014|]\s*\d{1,4}\s*[-\u2013\u2014|]$"),    # - 7 -
]


def _looks_like_page_number(text):
    t = text.strip()
    if not t:
        return False
    if _ROMAN.match(t):
        return True
    return any(p.match(t) for p in _NUMBER_PATTERNS)


def _normalize(text):
    """Lowercase, digits replaced by '#', so 'Chapter 3 | Book' matches 'Chapter 4 | Book'."""
    t = re.sub(r"\d+", "#", text.lower())
    t = re.sub(r"[^\w#]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _band(block, page, margin_ratio):
    """Returns 'top', 'bottom', or None, based on the block's vertical centre."""
    _, y0, _, y1 = block.bbox
    centre = (y0 + y1) / 2
    if centre < page.height * margin_ratio:
        return "top"
    if centre > page.height * (1 - margin_ratio):
        return "bottom"
    return None


def remove_margins(document, margin_ratio=0.08, repeat_ratio=0.5, min_repeat_pages=3):
    """
    Removes running headers, footers and page numbers in place.
    A block is removed only when at least two signals agree:
      1. it sits in the top or bottom margin band
      2. the same text repeats in that band on many pages
      3. it looks like a page number
    Every removal is recorded in page.removed for review.
    """
    pages = [p for p in document.pages if p.blocks]
    if not pages:
        return
    needed = max(min_repeat_pages, int(len(pages) * repeat_ratio))

    counts = {}
    for p in pages:
        seen = set()
        for b in p.blocks:
            band = _band(b, p, margin_ratio)
            norm = _normalize(b.text)
            if band and norm:
                key = (band, norm)
                if key not in seen:
                    seen.add(key)
                    counts[key] = counts.get(key, 0) + 1

    for p in pages:
        kept = []
        for b in p.blocks:
            band = _band(b, p, margin_ratio)
            if band is None:
                kept.append(b)
                continue
            norm = _normalize(b.text)
            signals = [f"{band} margin"]
            if norm and counts.get((band, norm), 0) >= needed:
                signals.append("repeats on other pages")
            if _looks_like_page_number(b.text):
                signals.append("page-number pattern")
            if len(signals) >= 2:
                p.removed.append((" + ".join(signals), b.text))
            else:
                kept.append(b)
        p.blocks = kept


def write_removal_log(document, path):
    """Writes every removed block to a text file so you can check the rules."""
    try:
        with open(path, "w", encoding="utf-8") as f:
            for page in document.pages:
                for reason, text in page.removed:
                    f.write(f"page {page.number}\t{reason}\t{text}\n")
    except OSError as e:
        raise PdfExtractorError(f"Cannot write removal log: {e}") from e


def _save_blocks(path, blocks):
    tmp = path + ".part"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump([asdict(b) for b in blocks], f, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError as e:
        raise PdfExtractorError(f"Cannot write OCR cache {path}: {e}") from e


def _load_blocks(path):
    """Returns the cached blocks, or None if the cache file is corrupt."""
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        return [Block(text=r["text"], bbox=tuple(r["bbox"]), font_size=r["font_size"],
                      bold=r["bold"], source=r["source"], confidence=r["confidence"])
                for r in raw]
    except (OSError, ValueError, KeyError, TypeError):
        return None


# ---------------------------------------------------------------------------
# Extractor
# ---------------------------------------------------------------------------

class PdfExtractor:
    """
    Parameters:
        path            Path to the PDF file.
        pages           (start, end) 1-based inclusive range, or None for all pages.
        min_text_chars  Pages with fewer text characters are treated as having no readable text.
        margin_ratio    Height fraction treated as header or footer band, 0 to 0.3.
    """

    def __init__(self, path, pages=None, min_text_chars=30, margin_ratio=0.08):
        validate_pdf_file(path)
        if fitz is None:
            raise DependencyError("PyMuPDF is not installed. Run: pip install pymupdf")
        if not (0 <= margin_ratio <= 0.3):
            raise PdfExtractorError(f"margin_ratio must be between 0 and 0.3, got {margin_ratio}.")
        if min_text_chars < 0:
            raise PdfExtractorError("min_text_chars cannot be negative.")
        self.path = path
        self.pages = pages
        self.min_text_chars = min_text_chars
        self.margin_ratio = margin_ratio

    def extract(self):
        """Reads the PDF and returns a Document. Raises a PdfExtractorError subclass on failure."""
        doc = self._open()
        try:
            start, end = self._resolve_range(doc.page_count)
            result = Document(path=self.path, page_count=doc.page_count,
                              outline=self._read_outline(doc))
            for number in range(start, end + 1):
                page = self._extract_page(doc, number)
                result.warnings.extend(page.warnings)
                result.pages.append(page)
        finally:
            doc.close()

        remove_margins(result, self.margin_ratio)

        if all(p.method in ("empty", "failed") for p in result.pages):
            raise PdfReadError("No readable text was found. The PDF may be scanned images, "
                               "which this version cannot read (OCR is not used).")
        return result

    def _open(self):
        try:
            doc = fitz.open(self.path)
        except Exception as e:
            raise PdfReadError(f"Cannot open the PDF (it may be corrupted): {e}") from e
        if doc.needs_pass and not doc.authenticate(""):
            doc.close()
            raise PdfReadError("The PDF is password protected. Remove the password first.")
        if doc.page_count == 0:
            doc.close()
            raise PdfReadError("The PDF has no pages.")
        return doc

    def _resolve_range(self, total):
        if self.pages is None:
            return 1, total
        start, end = self.pages
        if not (1 <= start <= end <= total):
            raise PdfExtractorError(f"Page range {start}-{end} is outside 1-{total}.")
        return start, end

    @staticmethod
    def _read_outline(doc):
        try:
            toc = doc.get_toc(simple=True)
        except Exception:
            return []
        return [(level, title.strip(), page)
                for level, title, page in toc
                if title.strip() and page >= 1]

    def _extract_page(self, doc, number):
        fpage = doc[number - 1]
        page = Page(number=number, width=fpage.rect.width,
                    height=fpage.rect.height, method="empty")
        try:
            chars = len(fpage.get_text("text").strip())
            if chars == 0:
                page.warnings.append(
                    f"Page {number} has no text layer (likely a scanned image). Skipped.")
            elif chars < self.min_text_chars:
                page.warnings.append(
                    f"Page {number} has very little text ({chars} chars). Likely an image or "
                    f"chapter opener. Skipped.")
            else:
                page.blocks = self._text_blocks(fpage, self.margin_ratio)
                page.method = "text" if page.blocks else "empty"
        except Exception as e:
            page.method = "failed"
            page.blocks = []
            page.warnings.append(f"Page {number} could not be read: {e}")
        return page

    @staticmethod
    def _text_blocks(fpage, margin_ratio):
        """Digital text. Lines in the header or footer band become separate blocks,
        so running headers and page numbers are checked on their own."""
        height = fpage.rect.height
        blocks = []
        for b in fpage.get_text("dict")["blocks"]:
            if b.get("type") != 0:          # 0 = text, 1 = image
                continue
            groups = []
            for line in b["lines"]:
                y0, y1 = line["bbox"][1], line["bbox"][3]
                cy = (y0 + y1) / 2
                in_margin = cy < height * margin_ratio or cy > height * (1 - margin_ratio)
                if groups and groups[-1][0] == in_margin:
                    groups[-1][1].append(line)
                else:
                    groups.append((in_margin, [line]))
            for _, lines in groups:
                block = PdfExtractor._line_group_to_block(lines)
                if block:
                    blocks.append(block)
        return blocks

    @staticmethod
    def _line_group_to_block(lines):
        text_lines, size_total, bold_chars, total_chars = [], 0.0, 0, 0
        for line in lines:
            parts = []
            for span in line["spans"]:
                t = span["text"]
                n = len(t.strip())
                if n == 0:
                    continue
                parts.append(t)
                total_chars += n
                size_total += span["size"] * n
                if span["flags"] & 16 or "bold" in span.get("font", "").lower():
                    bold_chars += n
            if parts:
                text_lines.append("".join(parts).strip())
        text = _join_lines(text_lines)
        if not text or total_chars == 0:
            return None
        return Block(
            text=text,
            bbox=(min(l["bbox"][0] for l in lines), min(l["bbox"][1] for l in lines),
                  max(l["bbox"][2] for l in lines), max(l["bbox"][3] for l in lines)),
            font_size=round(size_total / total_chars, 1),
            bold=bold_chars * 2 > total_chars,
            source="text",
            confidence=100.0,
        )

def write_text(document, path):
    """Writes the cleaned text to a .txt file, one paragraph per block, with a blank line between them."""
    try:
        with open(path, "w", encoding="utf-8") as f:
            for page in document.pages:
                for block in page.blocks:
                    f.write(block.text + "\n\n")
    except OSError as e:
        raise PdfExtractorError(f"Cannot write text file {path}: {e}") from e
    return path

# ---------------------------------------------------------------------------
# Self-tests. Run with: python pdf_extractor.py
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# Self-tests. Run with: python pdf_extractor.py
# ---------------------------------------------------------------------------

def _expect(exc_type, func, *args, **kwargs):
    try:
        func(*args, **kwargs)
    except exc_type:
        return
    except Exception as e:
        raise AssertionError(f"expected {exc_type.__name__}, got {type(e).__name__}: {e}")
    raise AssertionError(f"expected {exc_type.__name__}, but nothing was raised")


def _make_digital_pdf(path, pages=5):
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page(width=612, height=792)
        page.insert_text((72, 30), "My Great Book", fontsize=9)      # header
        page.insert_text((300, 770), str(i + 1), fontsize=9)          # page number
        if i == 0:
            page.insert_text((72, 110), "Chapter One", fontsize=20)
        elif i == 2:
            page.insert_text((72, 110), "Chapter Two", fontsize=20)
        page.insert_textbox(fitz.Rect(72, 130, 540, 700),
                            f"This is body text on page {i + 1}. " * 12, fontsize=11)
    doc.set_toc([[1, "Chapter One", 1], [1, "Chapter Two", 3]])
    doc.save(path)
    doc.close()


def _make_blank_pdf(path):
    doc = fitz.open()
    doc.new_page()
    doc.save(path)
    doc.close()


def _make_encrypted_pdf(path):
    doc = fitz.open()
    doc.new_page().insert_text((72, 100), "Secret text", fontsize=12)
    doc.save(path, encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="secret", owner_pw="owner")
    doc.close()


def test_missing_file(tmp):
    _expect(FileError, PdfExtractor, os.path.join(tmp, "missing.pdf"))


def test_empty_file(tmp):
    p = os.path.join(tmp, "empty.pdf")
    open(p, "wb").close()
    _expect(FileError, PdfExtractor, p)


def test_not_a_pdf(tmp):
    p = os.path.join(tmp, "notes.pdf")
    with open(p, "w", encoding="utf-8") as f:
        f.write("just plain text, not a PDF")
    _expect(FileError, PdfExtractor, p)


def test_corrupted_pdf(tmp):
    p = os.path.join(tmp, "broken.pdf")
    with open(p, "wb") as f:
        f.write(b"%PDF-1.4\nthis is not a real pdf body")
    _expect(PdfReadError, lambda: PdfExtractor(p).extract())


def test_bad_parameters(tmp):
    p = os.path.join(tmp, "digital.pdf")
    _make_digital_pdf(p)
    _expect(PdfExtractorError, PdfExtractor, p, margin_ratio=0.9)
    _expect(PdfExtractorError, PdfExtractor, p, min_text_chars=-1)


def test_encrypted_pdf(tmp):
    p = os.path.join(tmp, "encrypted.pdf")
    _make_encrypted_pdf(p)
    _expect(PdfReadError, lambda: PdfExtractor(p).extract())


def test_digital_extraction(tmp):
    p = os.path.join(tmp, "digital.pdf")
    _make_digital_pdf(p)
    doc = PdfExtractor(p).extract()
    assert doc.page_count == 5, f"page_count was {doc.page_count}"
    assert len(doc.pages) == 5, f"pages returned: {len(doc.pages)}"
    assert all(pg.method == "text" for pg in doc.pages), [pg.method for pg in doc.pages]


def test_header_footer_removed(tmp):
    p = os.path.join(tmp, "digital.pdf")
    _make_digital_pdf(p)
    doc = PdfExtractor(p).extract()
    for pg in doc.pages:
        for b in pg.blocks:
            assert "My Great Book" not in b.text, f"header leaked on page {pg.number}"
            assert not b.text.strip().isdigit(), f"page number leaked on page {pg.number}"
    removed = sum(len(pg.removed) for pg in doc.pages)
    assert removed >= 10, f"expected at least 10 removals (5 headers, 5 numbers), got {removed}"


def test_body_preserved(tmp):
    p = os.path.join(tmp, "digital.pdf")
    _make_digital_pdf(p)
    doc = PdfExtractor(p).extract()
    for pg in doc.pages:
        joined = " ".join(b.text for b in pg.blocks)
        assert f"body text on page {pg.number}" in joined, f"body missing on page {pg.number}"


def test_chapter_title_detected(tmp):
    p = os.path.join(tmp, "digital.pdf")
    _make_digital_pdf(p)
    doc = PdfExtractor(p).extract()
    titles = [b for b in doc.pages[0].blocks if "Chapter One" in b.text]
    assert titles, "'Chapter One' not found on page 1"
    assert titles[0].font_size >= 18, f"font size was {titles[0].font_size}"


def test_outline_read(tmp):
    p = os.path.join(tmp, "digital.pdf")
    _make_digital_pdf(p)
    doc = PdfExtractor(p).extract()
    assert doc.outline == [(1, "Chapter One", 1), (1, "Chapter Two", 3)], doc.outline


def test_page_range(tmp):
    p = os.path.join(tmp, "digital.pdf")
    _make_digital_pdf(p)
    doc = PdfExtractor(p, pages=(2, 3)).extract()
    assert [pg.number for pg in doc.pages] == [2, 3]


def test_invalid_page_range(tmp):
    p = os.path.join(tmp, "digital.pdf")
    _make_digital_pdf(p)
    _expect(PdfExtractorError, lambda: PdfExtractor(p, pages=(4, 9)).extract())


def test_blank_pdf_reports_no_text(tmp):
    p = os.path.join(tmp, "blank.pdf")
    _make_blank_pdf(p)
    _expect(PdfReadError, lambda: PdfExtractor(p).extract())


def test_join_lines(tmp):
    assert _join_lines(["This is an exam-", "ple of text", "next line"]) == \
        "This is an example of text next line"
    assert _join_lines(["Well-", "Known"]) == "Well-Known"


def test_page_number_detection(tmp):
    for text in ["12", "xii", "Page 4 of 90", "3/10", "- 7 -"]:
        assert _looks_like_page_number(text), f"should match: {text!r}"
    for text in ["civil", "Chapter 4", "The end", ""]:
        assert not _looks_like_page_number(text), f"should not match: {text!r}"


def test_removal_log(tmp):
    p = os.path.join(tmp, "digital.pdf")
    _make_digital_pdf(p)
    doc = PdfExtractor(p).extract()
    log = os.path.join(tmp, "removed.txt")
    write_removal_log(doc, log)
    with open(log, encoding="utf-8") as f:
        content = f.read()
    assert "My Great Book" in content, "removal log is missing the header"


def run_self_tests():
    if fitz is None:
        print("FAILED: PyMuPDF is not installed. Run: pip install pymupdf")
        return 1

    tests = [
        test_missing_file, test_empty_file, test_not_a_pdf, test_corrupted_pdf,
        test_bad_parameters, test_encrypted_pdf, test_digital_extraction,
        test_header_footer_removed, test_body_preserved, test_chapter_title_detected,
        test_outline_read, test_page_range, test_invalid_page_range,
        test_blank_pdf_reports_no_text, test_join_lines, test_page_number_detection,
        test_removal_log,
    ]
    passed = failed = 0
    with tempfile.TemporaryDirectory() as tmp:
        for test in tests:
            name = test.__name__
            try:
                test(tmp)
                passed += 1
                print(f"  PASS  {name}")
            except Exception as e:
                failed += 1
                print(f"  FAIL  {name}: {e}")

    print(f"\n{passed} passed, {failed} failed")
    return 0 if failed == 0 else 1


def _summarize(path):
    try:
        doc = PdfExtractor(path).extract()
    except PdfExtractorError as e:
        print(f"Error [{type(e).__name__}]: {e}")
        sys.exit(1)

    base = os.path.splitext(path)[0]
    text_out = write_text(doc, base + ".txt")
    log_out = base + "_removed.txt"
    write_removal_log(doc, log_out)

    methods = {}
    for pg in doc.pages:
        methods[pg.method] = methods.get(pg.method, 0) + 1
    kept = sum(len(pg.blocks) for pg in doc.pages)
    removed = sum(len(pg.removed) for pg in doc.pages)
    print(f"Pages: {doc.page_count}  methods: {methods}")
    print(f"Blocks kept: {kept}  margin items removed: {removed}")
    print(f"Outline entries: {len(doc.outline)}")
    print(f"Text saved to: {text_out}")
    print(f"Removed items logged to: {log_out}")
    for w in doc.warnings[:10]:
        print(f"Warning: {w}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        _summarize(sys.argv[1])
    else:
        sys.exit(run_self_tests())
