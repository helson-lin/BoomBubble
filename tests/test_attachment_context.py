import io

from pypdf import PdfWriter

from boombuble.agents.attachment_context import extract_attachment_text


def test_html_attachment_extracts_visible_text_only():
    raw = b"""
    <html><head><style>.hidden { display: none }</style></head>
    <body><h1>Product Brief</h1><p>All-day battery</p><script>alert(1)</script></body></html>
    """

    text = extract_attachment_text(raw, name="brief.html", mime_type="text/html")

    assert "Product Brief" in text
    assert "All-day battery" in text
    assert "display: none" not in text
    assert "alert(1)" not in text


def test_markdown_attachment_preserves_readable_source():
    text = extract_attachment_text(
        "# 产品说明\n- 全天续航\n- 轻量设计".encode(),
        name="brief.md",
        mime_type="text/markdown",
    )

    assert "全天续航" in text
    assert "轻量设计" in text


def test_pdf_attachment_reads_supported_document():
    buffer = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.write(buffer)

    text = extract_attachment_text(
        buffer.getvalue(),
        name="brief.pdf",
        mime_type="application/pdf",
    )

    assert text == ""
