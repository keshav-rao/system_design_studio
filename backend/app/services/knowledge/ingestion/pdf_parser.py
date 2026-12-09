import io
from typing import BinaryIO

import pypdf

from app.core.config import settings
from app.schemas.knowledge import CollectionType, KnowledgeChunk
from app.services.knowledge.ingestion.chunker import HeadingAwareChunker
from app.services.knowledge.ingestion.llama_chunker import LlamaIndexChunker


class PDFParser:
    """Extracts text and page numbers from PDF documents and chunks them."""

    def __init__(self, chunker: HeadingAwareChunker | LlamaIndexChunker | None = None):
        self.chunker: HeadingAwareChunker | LlamaIndexChunker = (
            chunker or HeadingAwareChunker()
        )

    def parse_pdf(
        self,
        pdf_source: bytes | BinaryIO | str,
        source_id: str,
        title: str,
        collection: CollectionType,
        licence: str = "CC-BY-4.0",
        publication_date: str | None = None,
        tags: list[str] | None = None,
    ) -> list[KnowledgeChunk]:
        tags = tags or []
        chunks: list[KnowledgeChunk] = []

        if isinstance(pdf_source, bytes):
            reader = pypdf.PdfReader(io.BytesIO(pdf_source))
        elif isinstance(pdf_source, str):
            reader = pypdf.PdfReader(pdf_source)
        else:
            reader = pypdf.PdfReader(pdf_source)

        for page_num, page in enumerate(reader.pages, start=1):
            if page_num > settings.GUARDRAIL_MAX_PDF_PAGES:
                break
            text = page.extract_text() or ""
            if not text.strip():
                continue

            page_chunks = self.chunker.chunk_markdown(
                content=text,
                source_id=source_id,
                title=f"{title} (p. {page_num})",
                collection=collection,
                licence=licence,
                publication_date=publication_date,
                tags=tags,
            )
            for c in page_chunks:
                c.page = page_num
                chunks.append(c)

        return chunks
