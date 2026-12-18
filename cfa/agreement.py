"""Split a credit agreement into sections and paragraphs, and search them.

Agreements in this project are plain text with headings such as
"Section 1.01 Definitions." or "SCHEDULE I - CONCENTRATION LIMITS".
Text before the first heading goes into a "Preamble" section.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field

_HEADING = re.compile(
    r"^\s*(?:(?:Section|SECTION)\s+(?P<sec>\d+\.\d+)|(?:SCHEDULE|Schedule)\s+(?P<sch>[IVXLC]+|\d+))\b[\s.:\-\u2013\u2014]*(?P<title>.*)$"
)
_WORD = re.compile(r"[a-z0-9]+")
_STOP = set("the a an of to in and or for on by any with as is be shall such that this which from at its".split())


def normalize(text: str) -> str:
    """Collapse whitespace and unify quotes/dashes so quotes can be matched exactly."""
    text = (text.replace("\u201c", '"').replace("\u201d", '"').replace("\u2018", "'")
            .replace("\u2019", "'").replace("\u2013", "-").replace("\u2014", "-"))
    return re.sub(r"\s+", " ", text).strip()


@dataclass
class Section:
    id: str
    title: str
    text: str
    paragraphs: list[str] = field(default_factory=list)


@dataclass
class Agreement:
    text: str
    sections: list[Section]

    @classmethod
    def parse(cls, text: str) -> "Agreement":
        sections: list[Section] = []
        current = Section("Preamble", "Preamble", "")
        lines: list[str] = []

        def close():
            body = "\n".join(lines).strip()
            if body or current.id != "Preamble":
                current.text = body
                current.paragraphs = [normalize(p) for p in re.split(r"\n\s*\n", body) if p.strip()]
                sections.append(current)

        for line in text.splitlines():
            m = _HEADING.match(line)
            if m:
                close()
                sid = m.group("sec") or f"Schedule {m.group('sch')}"
                current = Section(sid, m.group("title").strip().rstrip(".") or sid, "")
                lines = [line]
            else:
                lines.append(line)
        close()
        return cls(text=text, sections=sections)

    def section(self, section_id: str) -> Section | None:
        key = section_id.strip().lower().replace("section", "").strip()
        for s in self.sections:
            if s.id.lower() == key or s.id.lower() == section_id.strip().lower():
                return s
        return None

    def outline(self) -> list[dict]:
        return [{"section_id": s.id, "title": s.title, "chars": len(s.text)} for s in self.sections]

    def find_quote(self, quote: str) -> str | None:
        """Return the id of the first section whose text contains the quote (normalized), else None."""
        q = normalize(quote)
        if not q:
            return None
        for s in self.sections:
            if q in normalize(s.text):
                return s.id
        return None

    def search(self, query: str, k: int = 5) -> list[dict]:
        """Rank paragraphs by keyword overlap weighted by inverse document frequency."""
        paras = [(s.id, p) for s in self.sections for p in s.paragraphs]
        if not paras:
            return []
        docs = [Counter(w for w in _WORD.findall(p.lower()) if w not in _STOP) for _, p in paras]
        df = Counter(w for d in docs for w in d)
        n = len(docs)
        q = [w for w in _WORD.findall(query.lower()) if w not in _STOP]
        scored = []
        for (sid, p), d in zip(paras, docs):
            score = sum((1 + math.log(d[w])) * math.log(1 + n / df[w]) for w in q if d[w])
            if score > 0:
                scored.append((score, sid, p))
        scored.sort(key=lambda x: -x[0])
        return [{"section_id": sid, "score": round(sc, 2), "text": p} for sc, sid, p in scored[:k]]
