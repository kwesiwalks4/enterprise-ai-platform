from app.services.text_processing_service import chunk_document, clean_text


def test_clean_text_removes_page_noise():
    raw = "Title\r\nPage 3 of 10\n\n\n\nBody   text\x07 here\n  - 4 -  \nEnd"
    out = clean_text(raw)
    assert "Page 3" not in out and "- 4 -" not in out and "\x07" not in out
    assert "Body text here" in out and "\n\n\n" not in out


def test_clean_text_empty():
    assert clean_text("") == ""


def test_chunks_overlap_and_offsets():
    text = " ".join(f"word{i}" for i in range(3000))
    chunks = chunk_document(text, chunk_size=200, chunk_overlap=50)
    assert len(chunks) > 10
    assert [c["chunk_index"] for c in chunks] == list(range(len(chunks)))
    for c in chunks:
        assert text[c["char_start"] : c["char_end"]] == c["content"]
        assert c["token_count"] <= 200
    # consecutive chunks overlap
    assert chunks[1]["char_start"] < chunks[0]["char_end"]


def test_chunk_empty():
    assert chunk_document("") == []
