"""Command line interface: arguments, messages and exit codes, no conversion logic."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from pdf2doc.convert import Format, Parser, convert_file
from pdf2doc.errors import ConvertError, describe

app = typer.Typer(no_args_is_help=True, pretty_exceptions_enable=False)


class Formulas(StrEnum):
    IMAGE = "image"
    LATEX = "latex"


@app.callback()
def main() -> None:
    """Convert PDF files to HTML or Word, entirely on this computer."""


@app.command()
def convert(
    source: Annotated[Path, typer.Argument(metavar="INPUT", help="A PDF, or a folder of PDFs.")],
    to: Annotated[Format, typer.Option(help="Output format.")],
    out: Annotated[
        Path | None, typer.Option(help="Output folder. Default: next to the PDF.")
    ] = None,
    formulas: Annotated[Formulas, typer.Option(help="How to show formulas.")] = Formulas.IMAGE,
    keep_toc: Annotated[
        bool, typer.Option("--keep-toc", help="Keep the table of contents.")
    ] = False,
    debug: Annotated[
        bool, typer.Option("--debug", help="Also write Docling's raw JSON, and show tracebacks.")
    ] = False,
) -> None:
    """Convert a PDF, or every PDF in a folder."""
    if formulas is Formulas.LATEX:
        _fail("--formulas latex is not supported yet. Use --formulas image.", code=2)
    files = _pdf_files(source)
    parser = _parser()
    failed = 0
    for path in files:
        try:
            target, warnings = convert_file(
                path, to, out or path.parent, parser, keep_toc=keep_toc, debug=debug
            )
        except Exception as exc:  # one bad PDF must not stop a folder run
            if debug and not isinstance(exc, ConvertError):
                raise
            failed += 1
            typer.echo(f"Error: {describe(exc, path.name)}", err=True)
            continue
        typer.echo(str(target))
        for warning in warnings:
            typer.echo(f"Warning: {path.name}: {warning}", err=True)
    if failed:
        if len(files) > 1:
            typer.echo(f"{failed} of {len(files)} files failed.", err=True)
        raise typer.Exit(1)


@app.command("app")
def app_command() -> None:
    """Open a page where you can drop a PDF and convert it."""
    from pdf2doc.app import run

    run(_parser(), lambda url: typer.echo(f"pdf2doc is open at {url}. Press Ctrl+C to stop."))


def _pdf_files(source: Path) -> list[Path]:
    if source.is_dir():
        files = sorted(p for p in source.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")
        if not files:
            _fail(f"No PDF files in {source}.")
        return files
    if not source.exists():
        _fail(f"{source} does not exist.")
    if source.suffix.lower() != ".pdf":
        _fail(f"{source} is not a PDF file.")
    return [source]


def _parser() -> Parser:
    # Docling takes seconds to import, which --help and usage errors should not pay for.
    from pdf2doc.parse import DoclingParser

    return DoclingParser()


def _fail(message: str, code: int = 1) -> None:
    typer.echo(f"Error: {message}", err=True)
    raise typer.Exit(code)
