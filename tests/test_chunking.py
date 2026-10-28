import pytest

from app.services.chunking import chunk_text


def test_short_text_returns_one_chunk() -> None:
    chunks = chunk_text("A short document.", chunk_size=50, overlap=5)
    assert len(chunks) == 1
    assert chunks[0].content == "A short document."
    assert chunks[0].index == 0


def test_long_text_has_overlap_and_stable_indexes() -> None:
    text = " ".join(f"word{i}" for i in range(100))
    chunks = chunk_text(text, chunk_size=80, overlap=15)
    assert len(chunks) > 1
    assert [chunk.index for chunk in chunks] == list(range(len(chunks)))
    assert all(0 < len(chunk.content) <= 80 for chunk in chunks)
    assert any(
        set(chunks[i].content.split()) & set(chunks[i + 1].content.split())
        for i in range(len(chunks) - 1)
    )


def test_blank_text_returns_no_chunks() -> None:
    assert chunk_text("  \n  ") == []


@pytest.mark.parametrize("size,overlap", [(0, 0), (10, 10), (10, 11), (10, -1)])
def test_invalid_chunk_settings_raise(size: int, overlap: int) -> None:
    with pytest.raises(ValueError):
        chunk_text("some text", chunk_size=size, overlap=overlap)
