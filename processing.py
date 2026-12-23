"""დოკუმენტის დამუშავება: ოთხი ეტაპი, რომელსაც PipelineWorker ასრულებს."""
import hashlib
import io
import logging
import os
import re
import sys
import time
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from pipeline import Step

# pypdf პროექტს თან ახლავს, ამიტომ pip install საჭირო არ არის
sys.path.append(str(Path(__file__).resolve().parent / "vendor"))

TITLES = ("დოკუმენტის ჩატვირთვა", "ფაილის შემოწმება",
          "ტექსტის დამუშავება", "ანგარიშის შექმნა")
PAUSE = 0.1  # მცირე პაუზა ნაბიჯებს შორის, რომ პროგრესი თვალით ჩანდეს
MAX_PAGES = 100
MAX_XML = 20 * 1024 * 1024

SIGNATURES = {".pdf": b"%PDF", ".docx": b"PK", ".odt": b"PK", ".png": b"\x89PNG",
              ".jpg": b"\xff\xd8", ".jpeg": b"\xff\xd8", ".rtf": b"{\\rtf",
              ".doc": b"\xd0\xcf\x11\xe0"}

SKILLS = {name: re.compile(pattern, re.IGNORECASE) for name, pattern in {
    "Python": r"\bpython\b", "Java": r"\bjava\b", "JavaScript": r"\bjavascript\b",
    "C++": r"(?<!\w)c\+\+", "C#": r"(?<!\w)c#", "SQL": r"\b\w*sql\b",
    "HTML": r"\bhtml5?\b", "CSS": r"\bcss3?\b", "PHP": r"\bphp\b",
    "React": r"\breact\b", "Git": r"\bgit(hub|lab)?\b", "Linux": r"\blinux\b",
    "Docker": r"\bdocker\b", "Excel": r"\bexcel\b", "PowerPoint": r"\bpower ?point\b",
    "Photoshop": r"\bphotoshop\b", "Figma": r"\bfigma\b",
    "კომპიუტერული ქსელები": r"კომპიუტერულ\w* ქსელ|\bnetworking\b",
    "ინგლისური ენა": r"ინგლისურ|\benglish\b", "გერმანული ენა": r"გერმანულ|\bgerman\b",
    "რუსული ენა": r"რუსულ|\brussian\b",
    "გუნდური მუშაობა": r"გუნდურ|\bteam ?work\b",
    "კომუნიკაცია": r"კომუნიკაცი|\bcommunication\b",
}.items()}


def check_format(extension, content):
    if not content.startswith(SIGNATURES.get(extension, b"")):
        raise ValueError(f"ფაილის შიგთავსი {extension} ფორმატს არ შეესაბამება")


def read_xml(content, member):
    """Word-ის (.docx) და .odt ფაილი ZIP არქივია, ტექსტი კი შიგნით XML-ში წერია."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        if archive.getinfo(member).file_size > MAX_XML:
            raise ValueError("დოკუმენტის ტექსტი ძალიან დიდია")
        data = archive.read(member)
    if b"<!DOCTYPE" in data:
        raise ValueError("დოკუმენტს დაუშვებელი სტრუქტურა აქვს")
    return [(node.tag.rsplit("}", 1)[-1], node)
            for node in ElementTree.fromstring(data).iter()]


def docx_text(content):
    parts = []
    for tag, node in read_xml(content, "word/document.xml"):
        if tag in ("p", "br"):
            parts.append("\n")
        elif tag == "tab":
            parts.append(" ")
        elif tag == "t":
            parts.append(node.text or "")
    return "".join(parts)


def odt_text(content):
    return "\n".join("".join(node.itertext()) for tag, node
                     in read_xml(content, "content.xml") if tag in ("p", "h"))


def plain_text(content):
    for encoding in ("utf-8-sig", "utf-16"):
        try:
            return content.decode(encoding)
        except UnicodeError:
            continue
    return content.decode("latin-1")


def rtf_text(content):
    data = content.decode("latin-1")
    data = re.sub(r"\\u(-?\d+) ?\??", lambda m: chr(int(m[1]) % 65536), data)
    data = re.sub(r"\{\\(?:fonttbl|colortbl|stylesheet|info|\*)[^{}]*(?:\{[^{}]*\}[^{}]*)*\}",
                  "", data)
    data = re.sub(r"\\(par|line)\b ?", "\n", data)
    return re.sub(r"\\[a-z]+-?\d* ?|\\'[0-9a-f]{2}|[{}]", "", data)


class Job:
    """ერთი დოკუმენტის დამუშავება. ეტაპები საერთო მონაცემებს აქ ინახავს."""

    def __init__(self, database, document, started_by, changed):
        self.db = database
        self.document = document
        self.started_by = started_by
        self.changed = changed
        self.extension = os.path.splitext(document["filename"])[1].lower()
        self.content = b""
        self.pages = []
        self.pdf = None
        self.note = ""
        self.report = {}

    def steps(self):
        works = ((5, self.load), (4, self.check), (12, self.analyse), (3, self.finish))
        return [Step(title, units, self.guard(action))
                for title, (units, action) in zip(TITLES, works)]

    def guard(self, action):
        def run(unit):
            time.sleep(PAUSE)
            try:
                action(unit)
            except Exception as error:
                self.db.set_status(self.document["id"], "error")
                self.changed()
                if isinstance(error, ValueError):
                    raise
                raise ValueError("ფაილი დაზიანებულია და ვერ იკითხება") from error
        return run

    # ---------- 1. ჩატვირთვა ----------
    def load(self, unit):
        size = self.document["size"]
        start, end = size * unit // 5, size * (unit + 1) // 5
        self.content += self.db.read_content(self.document["id"], start, end - start)

    # ---------- 2. შემოწმება ----------
    def check(self, unit):
        if unit == 0 and len(self.content) != self.document["size"]:
            raise ValueError("დოკუმენტი სრულად ვერ ჩაიტვირთა")
        if unit == 1:
            check_format(self.extension, self.content)
        if unit == 2 and self.extension == ".pdf":
            self.open_pdf()
        if unit == 3:
            self.report["sha256"] = hashlib.sha256(self.content).hexdigest()

    def open_pdf(self):
        from pypdf import PdfReader
        logging.getLogger("pypdf").setLevel(logging.CRITICAL)
        self.pdf = PdfReader(io.BytesIO(self.content))
        if self.pdf.is_encrypted and not self.pdf.decrypt(""):
            raise ValueError("PDF პაროლითაა დაცული")
        self.report["pages"] = len(self.pdf.pages)

    # ---------- 3. დამუშავება ----------
    def analyse(self, unit):
        if unit < 10:
            self.extract(unit)
        elif unit == 10:
            text = re.sub(r"[ \t\xa0]+", " ", "\n".join(self.pages))
            self.text = re.sub(r"\s*\n\s*", "\n", text).strip()
            self.report["words"] = len(re.findall(r"\w+", self.text))
            self.report["characters"] = len(self.text)
            self.report["preview"] = self.text[:400]
        else:
            self.report["skills"] = [name for name, pattern in SKILLS.items()
                                     if pattern.search(self.text)]
            self.report["emails"] = sorted(set(re.findall(
                r"[\w.+-]+@[\w-]+\.[\w.-]*\w", self.text)))[:5]
            self.report["phones"] = sorted(set(re.findall(
                r"(?<!\d)(?:\+995[ -]?)?5\d{2}(?:[ -]?\d{2,3}){2,3}(?!\d)", self.text)))[:5]

    def extract(self, unit):
        if self.pdf:
            pages = self.pdf.pages[:MAX_PAGES]
            for page in pages[len(pages) * unit // 10:len(pages) * (unit + 1) // 10]:
                self.pages.append(page.extract_text() or "")
        elif unit == 0:
            if self.extension == ".docx":
                self.pages.append(docx_text(self.content))
            elif self.extension == ".odt":
                self.pages.append(odt_text(self.content))
            elif self.extension == ".txt":
                self.pages.append(plain_text(self.content))
            elif self.extension == ".rtf":
                self.pages.append(rtf_text(self.content))
            else:
                self.note = "ამ ტიპის ფაილიდან ტექსტი არ იკითხება."

    # ---------- 4. ანგარიში ----------
    def finish(self, unit):
        if unit == 0:
            if not self.report["words"] and not self.note:
                self.note = "ტექსტი ვერ მოიძებნა. შესაძლოა დოკუმენტი დასკანერებულია."
            self.report.update(note=self.note, started_by=self.started_by)
        if unit == 2:
            self.db.save_report(self.document["id"], self.report)
            self.changed()
