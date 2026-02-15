"""Documentation compilation: markdown and PDF output."""

__all__ = ["DocCompiler", "PDFGenerator"]


def __getattr__(name: str):
    if name == "DocCompiler":
        from library_expert.compiler.doc_compiler import DocCompiler
        return DocCompiler
    if name == "PDFGenerator":
        from library_expert.compiler.pdf_generator import PDFGenerator
        return PDFGenerator
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
