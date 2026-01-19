#!/usr/bin/env python3
"""
MCP server for local lecture-note navigation.

Folder layout (as you described):
  src/
    server.py
    con-lec.pdf

Tools are read-only and designed for note-taking:
- conlec_lookup(note): best-effort "find where this is in the notes" + returns excerpts
- conlec_search(query): keyword/phrase search with snippets
- conlec_open(page, start_line, end_line): open a page with line numbers

This is an MCP STDIO server by default (good for LM Studio).
"""

from __future__ import annotations

import os
import subprocess
import time
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# --- deps ---
try:
    import fitz  # PyMuPDF
except Exception as e:  # pragma: no cover
    raise SystemExit(
        "Missing dependency: PyMuPDF. Install with: pip install pymupdf"
    ) from e

try:
    from fastmcp import FastMCP
except Exception as e:  # pragma: no cover
    raise SystemExit(
        "Missing dependency: FastMCP. Install with: pip install fastmcp"
    ) from e


HERE = Path(__file__).resolve().parent
DEFAULT_PDF = HERE / "con-lec.pdf"
PDF_PATH = Path(os.environ.get("CON_LEC_PDF", str(DEFAULT_PDF))).expanduser().resolve()

if not PDF_PATH.exists():  # fail fast: LM Studio will show a clear error
    raise FileNotFoundError(f"PDF not found: {PDF_PATH}")


def _collapse_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _safe_int(x: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, int(x)))


_STOPWORDS = {
    "the", "a", "an", "and", "or", "to", "of", "in", "on", "for", "with", "at", "by",
    "from", "as", "is", "are", "be", "been", "it", "this", "that", "these", "those",
    "we", "you", "i", "they", "he", "she", "not", "no", "yes", "if", "then", "else",
    "let", "where", "what", "how", "why", "can", "could", "should", "would",
}


def _extract_terms(note: str, max_terms: int = 8) -> List[str]:
    """
    Heuristic keyword extraction for note-taking.
    Prefers: ALLCAPS (LICQ/KKT/MFCQ), longer tokens, tokens with digits/symbols.
    """
    raw = note.strip()
    if not raw:
        return []

    # Keep math-ish symbols by turning separators into spaces but not deleting everything.
    cleaned = re.sub(r"[^\w\-\+\=\.\*\/\<\>\[\]\(\)\{\}\\]+", " ", raw)
    toks = [t for t in cleaned.split() if t]

    scored: List[Tuple[float, str]] = []
    seen = set()

    for t in toks:
        if len(t) < 2:
            continue
        tl = t.lower()
        if tl in _STOPWORDS:
            continue
        if tl in seen:
            continue
        seen.add(tl)

        score = 0.0
        # ALLCAPS acronyms (LICQ, KKT, MFCQ, etc.)
        if t.isupper() and len(t) <= 10:
            score += 5.0
        # contains digits (8.3, etc.)
        if any(ch.isdigit() for ch in t):
            score += 2.5
        # math-ish punctuation
        if any(ch in t for ch in ("*", "=", "<", ">", "\\", "/", "+", "-", ".")):
            score += 1.5
        # length preference
        score += min(len(t), 12) / 4.0

        scored.append((score, tl))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [term for _, term in scored[:max_terms]]


class PDFNotes:
    def __init__(self, pdf_path: Path):
        self.pdf_path = pdf_path
        self.doc = fitz.open(str(pdf_path))
        self.n_pages = self.doc.page_count

        # lazy caches
        self._raw: List[Optional[str]] = [None] * self.n_pages
        self._flat: List[Optional[str]] = [None] * self.n_pages
        self._lines: List[Optional[List[str]]] = [None] * self.n_pages

    def _load_page(self, idx0: int) -> None:
        if self._raw[idx0] is not None:
            return
        page = self.doc.load_page(idx0)
        raw = page.get_text("text", sort=True) or ""
        raw = raw.replace("\r\n", "\n").replace("\r", "\n")
        self._raw[idx0] = raw
        self._flat[idx0] = _collapse_ws(raw)
        self._lines[idx0] = [ln.rstrip("\n") for ln in raw.split("\n")]

    def flat(self, idx0: int) -> str:
        self._load_page(idx0)
        return self._flat[idx0] or ""

    def lines(self, idx0: int) -> List[str]:
        self._load_page(idx0)
        return self._lines[idx0] or [""]

    def search_phrase(
        self, query: str, max_results: int = 5, max_snippets: int = 3, context_chars: int = 90
    ) -> Dict[str, Any]:
        q = _collapse_ws(query)
        if not q:
            return {"query": "", "results": [], "total_pages": self.n_pages}

        q_low = q.lower()
        pat = re.escape(q_low)

        results: List[Dict[str, Any]] = []
        for i in range(self.n_pages):
            text = self.flat(i)
            if not text:
                continue
            low = text.lower()
            matches = list(re.finditer(pat, low))
            if not matches:
                continue

            snippets: List[str] = []
            for m in matches[:max_snippets]:
                a = max(0, m.start() - context_chars)
                b = min(len(text), m.end() + context_chars)
                snippets.append(text[a:b])
            results.append({"page": i + 1, "count": len(matches), "snippets": snippets})

        results.sort(key=lambda r: (-r["count"], r["page"]))
        return {"query": q, "results": results[:max_results], "total_pages": self.n_pages}

    def score_pages_by_terms(self, terms: List[str]) -> List[Tuple[int, float]]:
        """
        Returns list of (page_idx0, score) sorted descending.
        Score = sum over terms of occurrences in flattened page text.
        """
        if not terms:
            return []

        scored: List[Tuple[int, float]] = []
        for i in range(self.n_pages):
            text = self.flat(i)
            if not text:
                continue
            low = text.lower()
            s = 0.0
            for t in terms:
                if not t:
                    continue
                c = low.count(t)
                if c:
                    # mild weight by term length
                    s += c * (1.0 + min(len(t), 12) / 12.0)
            if s > 0:
                scored.append((i, s))

        scored.sort(key=lambda x: (-x[1], x[0]))
        return scored

    def excerpt_around_first_hit(
        self, page_idx0: int, terms: List[str], context_lines: int = 8, max_chars: int = 6000
    ) -> Dict[str, Any]:
        lines = self.lines(page_idx0)
        low_terms = [t.lower() for t in terms if t]

        hit_line: Optional[int] = None
        for j, ln in enumerate(lines):
            lo = ln.lower()
            if any(t in lo for t in low_terms):
                hit_line = j
                break

        if hit_line is None:
            # fallback: just return start of page
            start0, end0 = 0, min(len(lines), 1 + 2 * context_lines)
        else:
            start0 = max(0, hit_line - context_lines)
            end0 = min(len(lines), hit_line + context_lines + 1)

        numbered = []
        for k in range(start0, end0):
            numbered.append(f"{k+1:>4}: {lines[k]}")

        text = "\n".join(numbered)
        if len(text) > max_chars:
            text = text[: max_chars - 20] + "\n…(truncated)…"

        return {
            "page": page_idx0 + 1,
            "start_line": start0 + 1,
            "end_line": end0,
            "hit_line": (hit_line + 1) if hit_line is not None else None,
            "text": text,
        }

def _open_preview_at_page(pdf_path: Path, page: int) -> None:
    subprocess.run(["open", "-a", "Preview", str(pdf_path)], check=False)
    time.sleep(0.8)

    applescript = f'''
    tell application "Preview"
        activate
    end tell
    delay 0.2
    tell application "System Events"
        tell process "Preview"
            set frontmost to true
            keystroke "g" using {{command down, option down}}
            delay 0.2
            keystroke "{page}"
            delay 0.1
            key code 36
        end tell
    end tell
    '''
    subprocess.run(["osascript", "-e", applescript], check=False)



NOTES = PDFNotes(PDF_PATH)

mcp = FastMCP(name="con-lec-notes")


@mcp.prompt
def conopt_notetaking_style() -> str:
    """
    Short style guide for a note-taking companion.
    """
    return (
        "You are a continuous-optimization note-taking companion. "
        "When the user writes notes or asks 'where is this in the notes', "
        "use conlec_lookup(note) or conlec_search(query) + conlec_open(page) to ground your answer. "
        "Prefer the same terminology/symbols as the PDF. Cite page numbers explicitly."
    )


@mcp.tool(name="conlec_info", annotations={"readOnlyHint": True, "idempotentHint": True})
def conlec_info() -> Dict[str, Any]:
    """Info about the loaded lecture PDF."""
    return {
        "pdf_path": str(PDF_PATH),
        "total_pages": NOTES.n_pages,
    }


@mcp.tool(name="conlec_search", annotations={"readOnlyHint": True, "idempotentHint": True})
def conlec_search(query: str, max_results: int = 5, max_snippets: int = 3) -> Dict[str, Any]:
    """Search con-lec.pdf for an exact phrase (case-insensitive)."""
    max_results = _safe_int(max_results, 1, 20)
    max_snippets = _safe_int(max_snippets, 1, 10)
    return NOTES.search_phrase(query=query, max_results=max_results, max_snippets=max_snippets)


@mcp.tool(name="conlec_open", annotations={"readOnlyHint": True, "idempotentHint": True})
def conlec_open(page: int, start_line: int = 1, end_line: int = 140, max_chars: int = 9000) -> Dict[str, Any]:
    """Open a page with line numbers (pages are 1-indexed)."""
    p = _safe_int(page, 1, NOTES.n_pages)
    idx0 = p - 1
    lines = NOTES.lines(idx0)
    n_lines = len(lines)

    s = _safe_int(start_line, 1, max(1, n_lines))
    e = _safe_int(end_line, s, max(s, n_lines))

    chunk = []
    for k in range(s - 1, e):
        chunk.append(f"{k+1:>4}: {lines[k]}")

    text = "\n".join(chunk)
    if len(text) > max_chars:
        text = text[: max_chars - 20] + "\n…(truncated)…"

    return {
        "page": p,
        "total_pages": NOTES.n_pages,
        "page_total_lines": n_lines,
        "start_line": s,
        "end_line": e,
        "text": text,
    }


@mcp.tool(name="conlec_lookup", annotations={"readOnlyHint": True, "idempotentHint": True})
def conlec_lookup(note: str, max_pages: int = 2, context_lines: int = 8) -> Dict[str, Any]:
    """
    Best-effort: given a note you wrote, find likely pages/sections and return excerpts.
    Designed so the LLM can call ONE tool after you type notes.
    """
    max_pages = _safe_int(max_pages, 1, 6)
    context_lines = _safe_int(context_lines, 2, 25)

    terms = _extract_terms(note, max_terms=8)
    scored = NOTES.score_pages_by_terms(terms)

    excerpts: List[Dict[str, Any]] = []
    for (idx0, score) in scored[:max_pages]:
        ex = NOTES.excerpt_around_first_hit(idx0, terms=terms, context_lines=context_lines)
        ex["score"] = score
        excerpts.append(ex)

    return {
        "terms": terms,
        "total_pages": NOTES.n_pages,
        "results": excerpts,
        "note_preview": (note[:160] + "…") if len(note) > 160 else note,
    }

@mcp.tool(name="conlec_open_preview", annotations={"readOnlyHint": True})
def conlec_open_preview(page: int) -> dict:
    """
    Open the lecture PDF in macOS Preview at the given PDF page number.
    """
    if page < 1 or page > NOTES.n_pages:
        return {
            "ok": False,
            "error": f"Page must be between 1 and {NOTES.n_pages}"
        }

    _open_preview_at_page(PDF_PATH, page)

    return {
        "ok": True,
        "opened_page": page,
        "pdf_path": str(PDF_PATH)
    }



# if __name__ == "__main__":from mcp.server.fastmcp import FastMCP

if __name__ == "__main__":
    import sys
    print("[con-lec-notes] running (stdio)…", file=sys.stderr)
    mcp.run()

