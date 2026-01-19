# Continuous Optimization Notes MCP (local)

This is my local setup for navigating the Continuous Optimization lecture notes with a local LLM (LM Studio). The goal is: I can type natural questions/notes, the model finds the relevant pages in the PDF, shows the excerpt, and (optionally) opens the PDF in Preview at the right page.

## Files

```text
src/
├── con-lec.pdf
├── script.py
└── server.py
```

- `con-lec.pdf`: the lecture notes PDF (kept locally)
- `script.py`: macOS helper to open Preview at a given **PDF page**
- `server.py`: MCP stdio server exposing tools for search/open/lookup (+ Preview open)

## Requirements

- Python 3
- `pymupdf` (imported as `fitz`)
- `fastmcp`
- macOS only for Preview automation

Install deps:

```bash
pip install pymupdf fastmcp
```

> If `import fitz` fails with `ModuleNotFoundError: frontend`, you likely installed the wrong `fitz` package. Fix with:
```bash
pip uninstall -y fitz
pip install -U pymupdf
```

## `script.py` (Preview page jump)

Run:

```bash
cd src
python script.py
```

It prompts for a page number and jumps to that **PDF page** in Preview.

## `server.py` (MCP)

Run manually:

```bash
cd src
python server.py
```

It prints a startup line to stderr and then stays silent (stdio server). Don’t type into that terminal once it’s running.

### Tools exposed

- `conlec_info()` — PDF path + total pages
- `conlec_search(query)` — exact phrase search, returns matching PDF pages
- `conlec_lookup(note)` — keyword-based lookup for more natural notes/questions
- `conlec_open(page, start_line, end_line)` — show a page excerpt in chat with line numbers
- `conlec_open_preview(page)` — open the PDF in Preview at the given **PDF page** (macOS)

### Page number note

The tools use **PDF page numbers** (the page index inside the PDF), not the printed page numbers shown at the bottom of the lecture script. Sometimes those differ because of front matter.

## LM Studio / `mcp.json`

Minimal config:

```json
{
  "mcpServers": {
    "con-lec-notes": {
      "command": "python3",
      "args": ["server.py"],
      "cwd": "/absolute/path/to/src"
    }
  }
}
```

- Use an absolute path for `cwd`
- Since `con-lec.pdf` is in `src/`, no env vars are required

## Typical usage

I type something like:

> “When is the primal objective function exactly f on the feasible set? What page is this?”

The model then uses the MCP tools (search/lookup + open) to locate and display the relevant page(s), and can open Preview if I want.
