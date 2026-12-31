# pdf2doc

Converts PDF to HTML or Word on your own computer, using [Docling](https://github.com/docling-project/docling).
No cloud, no external LLM.

## Install

Works on macOS (Apple Silicon) and Windows. Needs [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run docling-tools models download layout tableformer            # macOS
uv run docling-tools models download layout tableformer rapidocr   # Windows
```

Download the models once; it is the only step that uses the network. They are cached in `.cache/docling/models` in your home folder. Set `DOCLING_ARTIFACTS_PATH` to use another folder.

## Use

As an app, with a page where you drop a PDF and press Convert: double-click `pdf2doc.command` (macOS) or `pdf2doc.bat` (Windows), or run

```sh
uv run pdf2doc app
```

Close the terminal window to stop it.

The page is served by the same program, to this computer only. HTML results come as a zip with their images.

In the terminal:

```sh
uv run pdf2doc convert report.pdf --to html
uv run pdf2doc convert report.pdf --to docx --out converted/
uv run pdf2doc convert folder-of-pdfs/ --to docx --out converted/
uv run pdf2doc convert --help                             # all options
```

For `report.pdf` you get, next to the PDF or in `--out`:

| File | Content |
|---|---|
| `report.html` + `report_images/`, or `report.docx` | The document |
| `report.report.json` | Counts, warnings, time, and the PDF page and box of each element |
| `report.docling.json` | Docling's raw output, only with `--debug` |

Element ids in the report (`e12`) are also the HTML ids and the Word bookmarks.

The exit code is 0 only if every file was converted. In a folder run, one bad file does not stop the others.

## Good to know

- Formulas become images, also in table cells. In running text this happens only where the PDF has no readable characters.
- `--formulas latex` is not supported yet.
- Pages without a text layer are read with OCR (built into macOS, RapidOCR on Windows) and listed as warnings.
- Tables that go on over a page break are joined, with a warning so you can check them.

## How it works

```mermaid
flowchart LR
  PDF --> parse --> normalize --> render_html --> HTML
  normalize --> render_docx --> Word
  parse -. "--debug" .-> JSON[raw JSON]
```

Only `parse.py` knows about Docling. `normalize.py` and its helpers are pure functions on the types in `model.py`.

## Develop

```sh
uv run pytest                               # fast, no models needed
uv run pytest -m docling                    # with the real models
UPDATE_GOLDEN=1 uv run pytest -k golden     # accept a changed HTML output, then review the diff
uv run ruff check && uv run ruff format --check && uv run mypy
```
