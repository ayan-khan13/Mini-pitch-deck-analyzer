import hashlib
import os
import re
import shutil
from pathlib import Path

import pymupdf as pdf
import pytesseract
from PIL import Image, ImageOps


def ocr_command():
    paths = [os.getenv("TESSERACT_CMD"), shutil.which("tesseract"),
             Path(os.getenv("ProgramFiles", "/opt")) / "Tesseract-OCR/tesseract.exe"]
    return next((str(p) for p in paths if p and Path(p).is_file()), None)


def render(page, side=2200):
    return page.get_pixmap(matrix=pdf.Matrix(side / max(page.rect), side / max(page.rect)),
                           colorspace=pdf.csRGB, alpha=False)


def extract(data: bytes):
    if len(data) > int(os.getenv("MAX_PDF_MB", "20")) * 1048576 or b"%PDF-" not in data[:1024]:
        raise ValueError("Please provide a readable PDF within the configured size limit.")
    command = ocr_command()
    slides = []
    with pdf.open(stream=data, filetype="pdf") as doc:
        if doc.needs_pass or not 1 <= len(doc) <= int(os.getenv("MAX_PAGES", "50")):
            raise ValueError("The PDF is locked, empty or exceeds the page limit.")
        for number in range(1, len(doc) + 1):
            page = doc.load_page(number - 1)
            blocks = page.get_text("blocks", sort=True)
            native = page.get_text("text", sort=True)
            if not isinstance(native, str):
                raise ValueError("Expected plain PDF text")
            native = native.strip()
            coverage = min(1, sum((pdf.Rect(i["bbox"]) & page.rect).get_area()
                                   for i in page.get_image_info()) / page.rect.get_area())
            warnings, lines, confidences = [], {}, []
            if coverage or len(native) < 35:
                if command:
                    try:
                        pytesseract.pytesseract.tesseract_cmd = command
                        pix = render(page)
                        image = ImageOps.autocontrast(Image.frombytes("RGB", (pix.width, pix.height), pix.samples).convert("L"))
                        words = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT, timeout=30)
                        for i, word in enumerate(words["text"]):
                            if word.strip():
                                key = tuple(words[k][i] for k in ("block_num","par_num","line_num"))
                                lines.setdefault(key, []).append(word)
                                confidences.append(float(words["conf"][i]))
                    except (RuntimeError, OSError) as exc:
                        warnings.append(f"OCR failed ({type(exc).__name__})")
                else:
                    warnings.append("Local OCR unavailable")
            ocr = "\n".join(" ".join(line) for line in lines.values())
            merged = "\n".join(dict.fromkeys(line.strip() for line in (native+"\n"+ocr).splitlines() if line.strip()))
            confidence = sum(confidences)/len(confidences) if confidences else None
            visual = (len(merged)<35 or bool(warnings) or (confidence is not None and confidence<82)
                      or bool(coverage > 0.025 and re.search(r"market|source|financial|table|chart|commission|projected|funding", merged, re.I)))
            slides.append(dict(slide_number=number, native_text=native, ocr_text=ocr,
                               normalized_text=merged, visual_observations=[], warnings=warnings,
                               printed_label=page.get_label() or None, ocr_confidence=confidence,
                               dimensions=list(page.rect)[2:], blocks=[list(b[:5]) for b in blocks],
                               image_coverage=coverage, needs_vision=visual))
    return slides


def digest(data):
    return hashlib.sha256(data).hexdigest()




