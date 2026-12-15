"""Track the current note heading while walking a document, so tables inherit their note number."""

import re


# ----------------------------------------------------------------------------------------------- note headings (while building)
NOTE_WORD = re.compile(r"^\s*(?:notes?|catatan|nota|anmerkung|附注)\s*(\d{1,3})\s*([a-z])?\s*[-–—:.)]*\s*(.*)$", re.I)
NUM_HEAD = re.compile(r"^\s*(\d{1,3})\s*[.)]\s*([^\d\W_].{1,110})$")                       # '5. Inventories'  (newlines are folded to spaces first)
ROMAN_HEAD = re.compile(r"^\s*([IVX]{1,6})\s*[.、]\s*(\d{1,3})?\s*(\S.{2,110})?$")             # 'V. Notes to ...'  /  'V.13 Fixed assets'
PARENT_SECTION = re.compile(r"parent|(?:the )?company'?s? (?:own )?financial statements|母公司|induk|entitas induk", re.I)
CONTINUED = re.compile(r"\(?\s*(continued|lanjutan|cont'?d\.?|续)\s*\)?", re.I)


class NoteTracker:
    """Follows the numbered note headings through the report so every table knows which note it sits in (even on continuation pages)."""

    def __init__(self):
        self.note, self.section, self.basis = None, None, None

    def feed(self, block, page):
        if block.get("label") == "header_footer":
            return
        raw = block.get("text") or ""
        text = re.sub(r"\s+", " ", raw).strip()
        if not text or len(text) > 160:
            return
        heading = block.get("label") == "heading"
        m = NOTE_WORD.match(text)
        if m:
            self._set(m.group(1), m.group(3), text, page)
            return
        m = ROMAN_HEAD.match(text)
        if m and (heading or re.search(r"\bnotes?\b|catatan", text, re.I)):
            if m.group(2):
                self.section = m.group(1)
                self._set(m.group(2), m.group(3) or "", text, page)
            elif m.group(3) and not re.match(r"[a-z]", m.group(3)):
                self.section, self.note = m.group(1), None            # 'V. Notes to the consolidated financial statements': a new numbering starts
                self.basis = "parent" if PARENT_SECTION.search(text) else None
            return
        m = NUM_HEAD.match(text)
        if m and (heading or text.isupper() or len(text.split()) <= 9) and not (text.endswith(".") and len(text.split()) > 8):
            self._set(m.group(1), m.group(2), text, page)

    def _set(self, ref, title, heading, page):
        title = CONTINUED.sub("", title or "").strip(" -–—:.")
        if self.note and self.note["ref"] == ref and self.note.get("section") == self.section and not title:
            return
        self.note = {"ref": ref, "section": self.section, "title": title or None, "heading": heading, "page": page, "basis": self.basis}

    def for_table(self, page):
        if not self.note:
            return None
        n = dict(self.note)
        n["inherited"] = n["page"] != page
        return n
