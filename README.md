# pdf2doc

Turn a PDF into a Word document or a web page (HTML). Drop the file on a page, press **Convert**, and download the result.

> **🔒 Your files stay on your computer.** Nothing is uploaded to the internet. The page opens in your browser, but it is run by your own computer, and no one else can reach it. The internet is only used to install the program.

## First time: install

You do this once. It downloads a lot, so it can take several minutes.

**1. Get the program.** On the [GitHub page](https://github.com/yenxu/pdf2doc), press **Code**, then **Download ZIP**. Unzip it and put the folder where you want to keep it.

**2. Install uv**, a small helper that installs everything else. Open **Terminal** (Mac) or **PowerShell** (Windows), paste the line for your computer and press Enter:

| | |
|---|---|
| Mac | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| Windows | `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 \| iex"` |

**3. Download the models that read the PDF.** Close the window and open a new one. Type `cd` and a space, drag the pdf2doc folder into the window, and press Enter. Then paste:

| | |
|---|---|
| Mac | `uv run docling-tools models download layout tableformer` |
| Windows | `uv run docling-tools models download layout tableformer rapidocr` |

## Every time: start

1. Open the pdf2doc folder and double-click **`pdf2doc.command`** (Mac) or **`pdf2doc.bat`** (Windows).
2. A text window opens, and then the page appears in your browser.
3. Drop a PDF on the page, choose **Word** or **HTML**, and press **Convert**.
4. Press **Download**. An HTML result is a zip file with the page and its images.
5. When you are done, stop the program: close the text window on a Mac, or press **Ctrl+C** in it on Windows.

The first PDF takes a little longer than the next ones.

## If something goes wrong

| Problem | What to do |
|---|---|
| The Mac says the file cannot be opened | Open **System Settings → Privacy & Security**, scroll down and press **Open Anyway** |
| Windows shows "Windows protected your PC" | Press **More info**, then **Run anyway** |
| "uv is not installed" | Do step 2 again, then open a new window |
| "Docling models not found" | Do step 3 again |
| The result has a warning | Compare that place with the PDF. Joined tables and scanned pages are the usual ones |

---

# Technical information

The rest is for those who are interested. You do not need it to use the program.

## Privacy

- The page is served on `127.0.0.1`, which only your own computer can reach. Requests from other websites are rejected.
- Conversion runs with [Docling](https://github.com/docling-project/docling)'s local models, in offline mode and with remote services turned off. No external LLM is used.
- The app keeps the PDF and the result in a temporary folder and deletes it when it stops. If Windows closes the app before that, the folder is deleted at the first start after 24 hours.

## Command line

```sh
uv run pdf2doc convert report.pdf --to html
uv run pdf2doc convert report.pdf --to docx --out converted/
uv run pdf2doc convert folder-of-pdfs/ --to docx --out converted/
uv run pdf2doc convert --help                # all options
uv run pdf2doc app                           # the page, same as double-clicking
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
- Models are cached in `.cache/docling/models` in your home folder. Set `DOCLING_ARTIFACTS_PATH` to use another folder.
- Runs on macOS (Apple Silicon) and Windows.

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
