"""Provider-neutral document extraction for Agent attachments."""

from __future__ import annotations

import asyncio
import io
import json
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from boombuble.storage import get_storage

MAX_ATTACHMENT_CHARS = 20_000
MAX_TOTAL_ATTACHMENT_CHARS = 50_000
MAX_PDF_PAGES = 40


class _VisibleHTMLText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        del attrs
        if tag.lower() in {"script", "style", "noscript"}:
            self.hidden_depth += 1
        elif tag.lower() in {"p", "br", "li", "h1", "h2", "h3", "h4", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript"}:
            self.hidden_depth = max(0, self.hidden_depth - 1)
        elif tag.lower() in {"p", "li", "h1", "h2", "h3", "h4", "tr"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden_depth and data.strip():
            self.parts.append(data)

    def text(self) -> str:
        return "\n".join(
            line.strip()
            for line in " ".join(self.parts).splitlines()
            if line.strip()
        )


def _decode_text(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def extract_attachment_text(raw: bytes, *, name: str, mime_type: str) -> str:
    suffix = Path(name).suffix.lower()
    if suffix == ".pdf" or mime_type == "application/pdf":
        reader = PdfReader(io.BytesIO(raw))
        pages = [
            str(page.extract_text() or "").strip()
            for page in reader.pages[:MAX_PDF_PAGES]
        ]
        return "\n\n".join(page for page in pages if page)

    text = _decode_text(raw)
    if suffix in {".html", ".htm"} or mime_type == "text/html":
        parser = _VisibleHTMLText()
        parser.feed(text)
        return parser.text()
    if suffix == ".json" or mime_type == "application/json":
        try:
            return json.dumps(json.loads(text), ensure_ascii=False, indent=2)
        except (TypeError, ValueError):
            return text
    return text


async def load_attachment_context(files: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Load a bounded text representation that works across all LLM channels."""

    storage = get_storage()
    context: list[dict[str, str]] = []
    remaining = MAX_TOTAL_ATTACHMENT_CHARS
    for item in files[:10]:
        if remaining <= 0 or not isinstance(item, dict):
            break
        uri = str(item.get("uri") or "").strip()
        if not uri:
            continue
        name = str(item.get("name") or Path(uri).name or "附件")[:240]
        mime_type = str(item.get("mime_type") or "application/octet-stream")[:120]
        try:
            raw = await storage.get_bytes(uri)
            text = await asyncio.to_thread(
                extract_attachment_text,
                raw,
                name=name,
                mime_type=mime_type,
            )
        except Exception:  # noqa: BLE001
            text = "[附件内容无法解析，请根据文件名和用户说明继续。]"
        clean = text.strip() or "[附件未包含可提取的文本。]"
        clean = clean[: min(MAX_ATTACHMENT_CHARS, remaining)]
        remaining -= len(clean)
        context.append({"name": name, "mime_type": mime_type, "content": clean})
    return context
