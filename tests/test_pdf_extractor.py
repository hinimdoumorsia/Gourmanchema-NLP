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


# ---------------------------------------------------------------------------
# PageBlockBuilder (stratégie de segmentation par défaut en v2)
# ---------------------------------------------------------------------------
from src.pdf_extractor import PageBlockBuilder  # noqa: E402


def test_page_block_builder_groups_pages_until_target():
    pages = [
        PageText(page_number=i, text="x" * 1000, used_ocr=False) for i in range(1, 5)
    ]
    builder = PageBlockBuilder(target_block_chars=2000, max_block_chars=3000, overlap_chars=0)
    blocks = builder.build_blocks(pages)
    # 4 pages de 1000 car., cible 2000 -> blocs de 2 pages chacun
    assert len(blocks) == 2
    assert blocks[0].page_range == (1, 2)
    assert blocks[1].page_range == (3, 4)


def test_page_block_builder_never_exceeds_max_chars_by_much():
    pages = [
        PageText(page_number=i, text="x" * 2500, used_ocr=False) for i in range(1, 4)
    ]
    builder = PageBlockBuilder(target_block_chars=2000, max_block_chars=3000, overlap_chars=0)
    blocks = builder.build_blocks(pages)
    # chaque page dépasse déjà la cible seule -> un bloc par page
    assert len(blocks) == 3
    for b in blocks:
        assert b.page_range[0] == b.page_range[1]


def test_page_block_builder_adds_overlap_marker_between_blocks():
    pages = [
        PageText(page_number=i, text=f"page{i} " + "y" * 1500, used_ocr=False) for i in range(1, 4)
    ]
    builder = PageBlockBuilder(target_block_chars=1500, max_block_chars=1600, overlap_chars=50)
    blocks = builder.build_blocks(pages)
    assert len(blocks) >= 2
    # le premier bloc ne doit jamais contenir de marqueur de contexte
    assert PageBlockBuilder._OVERLAP_MARKER_START not in blocks[0].raw_text
    # les blocs suivants doivent porter le contexte de la fin du bloc précédent
    assert PageBlockBuilder._OVERLAP_MARKER_START in blocks[1].raw_text


def test_page_block_builder_skips_empty_pages():
    pages = [
        PageText(page_number=1, text="contenu réel", used_ocr=False),
        PageText(page_number=2, text="   ", used_ocr=False),
        PageText(page_number=3, text="autre contenu", used_ocr=False),
    ]
    builder = PageBlockBuilder(target_block_chars=5, max_block_chars=10, overlap_chars=0)
    blocks = builder.build_blocks(pages)
    # aucune page vide ne doit générer un bloc à part entière
    assert all(b.raw_text.strip() for b in blocks)
