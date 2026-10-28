from dataclasses import dataclass


@dataclass(frozen=True)
class TextChunk:
    index: int
    content: str


def chunk_text(text: str, chunk_size: int = 1200, overlap: int = 180) -> list[TextChunk]:
    """Split text into bounded chunks with character overlap and word boundaries.

    This baseline uses character counts rather than tokens or semantic boundaries.
    """
    normalized = text.strip()
    if not normalized:
        return []
    if chunk_size < 1:
        raise ValueError("chunk_size must be positive")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be >= 0 and smaller than chunk_size")

    chunks: list[TextChunk] = []
    start = 0
    while start < len(normalized):
        end = min(start + chunk_size, len(normalized))
        if end < len(normalized):
            boundary = normalized.rfind(" ", start + int(chunk_size * 0.6), end)
            if boundary > start:
                end = boundary
        content = normalized[start:end].strip()
        if content:
            chunks.append(TextChunk(index=len(chunks), content=content))
        if end >= len(normalized):
            break

        next_start = max(0, end - overlap)
        while next_start < end and normalized[next_start].isspace():
            next_start += 1
        start = next_start if next_start > start else end
    return chunks
