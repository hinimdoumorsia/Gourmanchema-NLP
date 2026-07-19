from src.pdf_extractor import EntrySegmenter, PageText, TextCleaner


def test_text_cleaner_removes_hyphen_breaks():
    raw = "adaa n. coupe-\ncoupe pour couper le bois"
    cleaned = TextCleaner.clean(raw)
    assert "coupe-\ncoupe" not in cleaned
    assert "coupecoupe" in cleaned


def test_text_cleaner_removes_edge_page_numbers():
    raw = "- 41 -\nàdáa n. coupe-coupe\nsuite du texte\n42"
    cleaned = TextCleaner.clean(raw)
    assert "41" not in cleaned
    assert not cleaned.endswith("42")
    assert "suite du texte" in cleaned


def test_text_cleaner_keeps_digit_lines_inside_text():
    # une ligne de chiffres en plein texte (numéro de sens, index...)
    # est une donnée légitime : elle ne doit plus être supprimée
    raw = "àdáa n. coupe-coupe\n42\nsuite du texte"
    cleaned = TextCleaner.clean(raw)
    assert "42" in cleaned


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


def test_segmenter_keeps_text_before_first_entry():
    # la fin d'une entrée commencée sur la page précédente ne doit pas
    # être jetée : elle doit apparaître dans un bloc de tête
    text = (
        "fin de la définition précédente, exemple restant.\n"
        "adaa n. coupe-coupe. Exemple.\n"
        "bori v. courir. Autre exemple.\n"
    )
    page = PageText(page_number=4, text=text, used_ocr=False)
    segmenter = EntrySegmenter()
    blocks = segmenter.segment_page(page)
    assert len(blocks) == 3
    assert blocks[0].raw_text.startswith("fin de la définition")
    assert blocks[1].raw_text.startswith("adaa")


def test_split_long_block_respects_line_boundaries():
    lines = [f"mot{i} " * 10 for i in range(10)]  # ~60 caractères par ligne
    text = "adaa n. coupe-coupe\n" + "\n".join(lines)
    page = PageText(page_number=5, text=text, used_ocr=False)
    segmenter = EntrySegmenter(max_block_chars=150)
    blocks = segmenter.segment_page(page)
    original_lines = set(l.strip() for l in text.split("\n"))
    for block in blocks:
        for line in block.raw_text.split("\n"):
            # chaque ligne d'un bloc doit être une ligne entière du texte
            # source : aucune coupure en plein milieu de ligne/mot
            assert line.strip() in original_lines


def test_starts_with_entry():
    segmenter = EntrySegmenter()
    assert segmenter.starts_with_entry("adaa n. coupe-coupe")
    assert segmenter.starts_with_entry("  bori v. courir")
    assert not segmenter.starts_with_entry("suite d'une définition coupée")


def test_segmenter_real_dictionary_format():
    # format réel du dictionnaire gourmantchéma : étiquettes complètes
    # (yèli., yènàali., interjection., Adverbe., synonyme:, Emprunt:...)
    # et lemme parfois seul sur sa ligne
    text = (
        "àbá\n"
        "yènàali. se, s', suppléant réfléchi IIè et\n"
        "VIIè classe; oneself, myself.\n"
        "ábáá interjection. exclamation d'appréciation,\n"
        "ah bon !; oh I see !\n"
        "abija synonyme: beliko, bija. yèli. petit mil; millet.\n"
        "àcíikà1 Emprunt: arabe. Adverbe. assurément; definitely.\n"
        "àlí\n"
        "yèli. constellation; star constellation.\n"
    )
    page = PageText(page_number=1, text=text, used_ocr=False)
    segmenter = EntrySegmenter()
    blocks = segmenter.segment_page(page)
    firsts = [b.raw_text.split("\n")[0] for b in blocks]
    assert firsts == [
        "àbá",
        "ábáá interjection. exclamation d'appréciation,",
        "abija synonyme: beliko, bija. yèli. petit mil; millet.",
        "àcíikà1 Emprunt: arabe. Adverbe. assurément; definitely.",
        "àlí",
    ]


def test_text_cleaner_removes_header_dates_and_sections():
    raw = "a\nàdágu\n16/03/2021\n1\nA - a\na\ndéf. les, préfixe pluriel"
    cleaned = TextCleaner.clean(raw)
    assert "16/03/2021" not in cleaned
    assert "A - a" not in cleaned
    assert "déf. les, préfixe pluriel" in cleaned
