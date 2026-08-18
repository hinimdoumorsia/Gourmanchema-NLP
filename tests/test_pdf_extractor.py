from src.pdf_extractor import EntrySegmenter, PageText, TextCleaner


def test_text_cleaner_removes_hyphen_breaks():
    raw = "adaa n. coupe-\ncoupe pour couper le bois"
    cleaned = TextCleaner.clean(raw)
    assert "coupe-\ncoupe" not in cleaned
    assert "coupecoupe" in cleaned


def test_text_cleaner_removes_isolated_page_numbers():
    raw = "àdáa n. coupe-coupe\n42\nsuite du texte"
    cleaned = TextCleaner.clean(raw)
    assert "\n42\n" not in cleaned


def test_text_cleaner_collapses_multiple_spaces():
    raw = "mot    avec     espaces"
    cleaned = TextCleaner.clean(raw)
    assert "  " not in cleaned


def test_segmenter_structured_split():
    text = (
        "adaa n. coupe-coupe. Exemple.\n"
        "bori v. courir. Autre exemple.\n"
        "waa adj. grand.\n"
    )
    page = PageText(page_number=1, text=text, used_ocr=False)
    segmenter = EntrySegmenter()
    blocks = segmenter.segment_page(page)
    assert len(blocks) == 3
    assert blocks[0].raw_text.startswith("adaa")
    assert blocks[1].raw_text.startswith("bori")


def test_segmenter_fallback_when_no_structure():
    text = "\n".join([f"ligne libre numero {i}" for i in range(20)])
    page = PageText(page_number=2, text=text, used_ocr=False)
    segmenter = EntrySegmenter(fallback_lines_per_block=5)
    blocks = segmenter.segment_page(page)
    assert len(blocks) == 4  # 20 lignes / 5 par bloc


def test_segmenter_empty_page_returns_no_blocks():
    page = PageText(page_number=3, text="   \n  \n", used_ocr=False)
    segmenter = EntrySegmenter()
    assert segmenter.segment_page(page) == []
