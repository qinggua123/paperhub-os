"""BibTeX and CSV export from stored paper rows.

Only fields present in the library are exported. A missing field is
omitted from BibTeX and left empty in CSV; nothing is invented. The
library has no journal column yet, so entries render as @misc unless a
row carries a journal name, in which case @article with that journal.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata

_STOPWORDS = {
    "a", "an", "the", "of", "on", "in", "for", "and", "to", "with",
    "via", "using", "towards", "toward", "from", "by", "at", "is",
}

_ESCAPES = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}


def escape_bibtex(text: str) -> str:
    collapsed = " ".join(str(text).split())
    return "".join(_ESCAPES.get(char, char) for char in collapsed)


def _fold(text: str) -> str:
    """Lowercase ASCII fold for citekeys: accents stripped, alnum only."""
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_only = decomposed.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]", "", ascii_only.lower())


def _surname(author: str) -> str:
    name = author.strip()
    if "," in name:  # "Last, First" form
        return _fold(name.split(",", 1)[0])
    parts = name.split()
    return _fold(parts[-1]) if parts else ""


def _title_word(title: str) -> str:
    # Fold accents before splitting so "Étude" yields "etude", and skip
    # fragments too short or numeric to identify the paper.
    decomposed = unicodedata.normalize("NFKD", title)
    ascii_only = decomposed.encode("ascii", "ignore").decode("ascii").lower()
    for token in re.split(r"[^a-z0-9]+", ascii_only):
        if len(token) >= 3 and not token.isdigit() and token not in _STOPWORDS:
            return token
    return "paper"


def citekey_base(row: dict) -> str:
    authors = row.get("authors") or []
    surname = _surname(authors[0]) if authors else ""
    year = str(row["year"]) if row.get("year") else "nd"
    return f"{surname or 'anon'}{year}{_title_word(row.get('title') or '')}"


def bibtex_entry_type(row: dict) -> str:
    return "article" if row.get("journal") else "misc"


def _bibtex_entry(row: dict, key: str) -> str:
    fields: list[tuple[str, str]] = []
    if row.get("title"):
        fields.append(("title", escape_bibtex(row["title"])))
    if row.get("authors"):
        fields.append(
            ("author", " and ".join(escape_bibtex(a) for a in row["authors"]))
        )
    if row.get("year"):
        fields.append(("year", str(row["year"])))
    if row.get("journal"):
        fields.append(("journal", escape_bibtex(row["journal"])))
    if row.get("doi"):
        fields.append(("doi", escape_bibtex(row["doi"])))
    if row.get("arxiv_id"):
        fields.append(("eprint", escape_bibtex(row["arxiv_id"])))
        fields.append(("archivePrefix", "arXiv"))
    if row.get("pdf_url"):
        fields.append(("url", escape_bibtex(row["pdf_url"])))
    if row.get("abstract"):
        fields.append(("abstract", escape_bibtex(row["abstract"])))
    lines = [f"@{bibtex_entry_type(row)}{{{key},"]
    lines += [f"  {name} = {{{value}}}," for name, value in fields]
    lines.append("}")
    return "\n".join(lines)


def render_bibtex(rows: list[dict]) -> str:
    used: dict[str, int] = {}
    entries = []
    for row in rows:
        base = citekey_base(row)
        seen = used.get(base, 0)
        used[base] = seen + 1
        # First use keeps the bare key; collisions get b, c, ... suffixes.
        if seen == 0:
            key = base
        elif seen < 26:
            key = base + chr(ord("a") + seen)
        else:
            key = f"{base}{seen}"
        entries.append(_bibtex_entry(row, key))
    return "\n\n".join(entries) + ("\n" if entries else "")


_CSV_COLUMNS = [
    "id", "title", "authors", "year", "doi", "arxiv_id",
    "sources", "pdf_url", "has_pdf",
]


def render_csv(rows: list[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(_CSV_COLUMNS)
    for row in rows:
        writer.writerow(
            [
                row.get("id", ""),
                row.get("title") or "",
                "; ".join(row.get("authors") or []),
                row.get("year") or "",
                row.get("doi") or "",
                row.get("arxiv_id") or "",
                ";".join(row.get("sources") or []),
                row.get("pdf_url") or "",
                "true" if row.get("has_pdf") else "false",
            ]
        )
    return buffer.getvalue()
