"""Markdown to PDF conversion using weasyprint."""

from __future__ import annotations

import logging
from pathlib import Path

from markdown_it import MarkdownIt
from pygments import highlight
from pygments.lexers import get_lexer_by_name, TextLexer
from pygments.formatters import HtmlFormatter

logger = logging.getLogger(__name__)

_CSS = """
body {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    font-size: 11pt;
    line-height: 1.6;
    color: #1a1a1a;
    max-width: 100%;
    margin: 0 auto;
    padding: 20px 40px;
}
h1 { font-size: 24pt; border-bottom: 2px solid #333; padding-bottom: 8px; page-break-after: avoid; }
h2 { font-size: 18pt; border-bottom: 1px solid #ccc; padding-bottom: 4px; page-break-after: avoid; }
h3 { font-size: 14pt; page-break-after: avoid; }
code { background: #f4f4f4; padding: 2px 6px; border-radius: 3px; font-size: 10pt; }
pre { background: #f8f8f8; border: 1px solid #e0e0e0; border-radius: 4px; padding: 12px; overflow-x: auto; font-size: 9pt; page-break-inside: avoid; }
pre code { background: none; padding: 0; }
blockquote { border-left: 4px solid #e74c3c; margin: 16px 0; padding: 8px 16px; background: #fff5f5; }
table { border-collapse: collapse; width: 100%; margin: 16px 0; }
th, td { border: 1px solid #ddd; padding: 8px 12px; text-align: left; }
th { background: #f4f4f4; font-weight: 600; }
hr { border: none; border-top: 1px solid #eee; margin: 24px 0; }
a { color: #2563eb; }
.highlight pre { background: #f8f8f8; }
@page { margin: 2cm; @bottom-center { content: counter(page); font-size: 9pt; color: #999; } }
"""


class PDFGenerator:
    """Convert markdown files to styled PDFs."""

    def __init__(self):
        self._md = MarkdownIt("commonmark", {"highlight": self._highlight_code})
        self._md.enable("table")

    def generate(self, markdown_path: Path, pdf_path: Path | None = None) -> Path:
        """Convert a markdown file to PDF.

        Args:
            markdown_path: Path to the markdown file.
            pdf_path: Output PDF path. Defaults to same name with .pdf extension.
        """
        markdown_path = Path(markdown_path)
        if pdf_path is None:
            pdf_path = markdown_path.with_suffix(".pdf")
        pdf_path = Path(pdf_path)

        # Read markdown
        md_content = markdown_path.read_text(encoding="utf-8", errors="replace")

        # Convert to HTML
        html_body = self._md.render(md_content)

        # Wrap in full HTML document
        html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>{_CSS}</style>
<style>{HtmlFormatter().get_style_defs('.highlight')}</style>
</head>
<body>
{html_body}
</body>
</html>"""

        # Generate PDF
        try:
            from weasyprint import HTML
            HTML(string=html).write_pdf(str(pdf_path))
            logger.info("Generated PDF: %s", pdf_path)
        except ImportError:
            logger.warning(
                "weasyprint not installed. Skipping PDF generation. "
                "Install with: pip install weasyprint"
            )
            return markdown_path
        except Exception as e:
            logger.error("PDF generation failed: %s", e)
            return markdown_path

        return pdf_path

    def generate_all(self, output_dir: Path) -> list[Path]:
        """Generate PDFs for all markdown files in the output directory."""
        output_dir = Path(output_dir)
        pdfs: list[Path] = []

        for md_file in output_dir.rglob("*.md"):
            pdf_path = md_file.with_suffix(".pdf")
            result = self.generate(md_file, pdf_path)
            if result.suffix == ".pdf":
                pdfs.append(result)

        return pdfs

    @staticmethod
    def _highlight_code(code: str, lang: str, _attrs: str) -> str:
        """Syntax-highlight code blocks."""
        try:
            lexer = get_lexer_by_name(lang)
        except Exception:
            lexer = TextLexer()

        formatter = HtmlFormatter(nowrap=True)
        highlighted = highlight(code, lexer, formatter)
        return f'<pre class="highlight"><code>{highlighted}</code></pre>'
