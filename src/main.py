"""
main.py
=======
Point d'entrée CLI du pipeline :

PDF -> extraction texte -> segmentation en blocs -> extraction LLM (avec
cache, EN PARALLÈLE) -> validation qualité -> génération dataset CSV/XLSX.

Usage :
    python -m src.main --input data/dictionnaire.pdf --output output/dataset.csv
    python -m src.main --input data/dictionnaire.pdf --provider groq --resume
    python -m src.main --input data/dictionnaire.pdf --start-page 10 --end-page 50
    python -m src.main --input data/dictionnaire.pdf --workers 10

Reprise après interruption :
    Un fichier de progression (`<output>.progress.json`) enregistre les
    block_id déjà traités avec succès. En cas de relance avec --resume,
    ces blocs sont ignorés (le cache LLM permettrait de toute façon de ne
    pas repayer l'appel, mais on évite ici même le coût de re-validation
    et de ré-écriture disque).

---------------------------------------------------------------------------
CHANGEMENT V2 : traitement parallèle
---------------------------------------------------------------------------
La v1 traitait les blocs strictement séquentiellement (~1 appel LLM à la
fois), ce qui était explicitement noté comme piste d'amélioration dans le
README pour un dictionnaire de plusieurs milliers de pages. La v2 utilise
un ThreadPoolExecutor (--workers, défaut settings.max_workers) :
- chaque thread fait son propre appel LLM + lit/écrit sa propre entrée de
  cache disque (clé = hash du bloc -> pas de collision d'écriture) ;
- seules l'écriture incrémentale du dataset et la mise à jour du fichier
  de progression sont protégées par un verrou, car elles doivent rester
  cohérentes entre threads.
Combiné à la réduction du nombre de blocs (segmentation v2, ~10x moins de
blocs qu'en v1 sur ce dictionnaire), le temps de traitement total d'un
grand PDF chute très fortement par rapport à la v1.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import List, Set

from config import settings, DATA_DIR, LOG_DIR, OUTPUT_DIR, get_extractor_mode
from src.cache import ExtractionCache
from src.dataset_builder import DatasetBuilder
from src.llm_extractor import LexicalLLMExtractor
from src.models import SenseEntry
from src.pdf_extractor import LexicalBlock, extract_lexical_blocks
from src.column_extractor import extract_lexical_blocks_two_column
from src.validator import QualityValidator


def setup_logging(log_path: Path, level: str) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        handlers=[
            logging.FileHandler(log_path, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )


logger = logging.getLogger("main")


class ProgressTracker:
    """Suivi thread-safe des block_id déjà traités, pour permettre une reprise propre."""

    def __init__(self, progress_path: Path):
        self.progress_path = progress_path
        self.done: Set[str] = set()
        self._lock = threading.Lock()
        if self.progress_path.exists():
            try:
                data = json.loads(self.progress_path.read_text(encoding="utf-8"))
                self.done = set(data.get("done_block_ids", []))
            except json.JSONDecodeError:
                logger.warning("Fichier de progression corrompu, redémarrage à zéro.")

    def mark_done(self, block_id: str) -> None:
        with self._lock:
            self.done.add(block_id)

    def save(self) -> None:
        with self._lock:
            self.progress_path.parent.mkdir(parents=True, exist_ok=True)
            self.progress_path.write_text(
                json.dumps({"done_block_ids": sorted(self.done)}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    def is_done(self, block_id: str) -> bool:
        with self._lock:
            return block_id in self.done


def parse_args(argv: List[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Pipeline d'extraction lexicale Gourmantchéma -> Français -> Anglais."
    )
    parser.add_argument("--input", required=True, help="Chemin vers le PDF source.")
    parser.add_argument(
        "--output", default=str(OUTPUT_DIR / "dataset.csv"), help="Chemin du CSV de sortie."
    )
    parser.add_argument(
        "--provider",
        default=None,
        choices=["anthropic", "claude", "groq", "gemini", "openrouter"],
        help="Fournisseur LLM à utiliser (défaut: valeur de DEFAULT_LLM_PROVIDER dans .env).",
    )
    parser.add_argument("--start-page", type=int, default=1, help="Première page à traiter (1-indexé, relatif au fichier passé en --input).")
    parser.add_argument("--end-page", type=int, default=None, help="Dernière page à traiter (incluse, relatif au fichier passé en --input).")
    parser.add_argument(
        "--page-offset",
        type=int,
        default=0,
        help=(
            "Décalage de SECOURS, utilisé seulement sur les pages où la "
            "détection automatique du numéro imprimé échoue (voir "
            "--disable-page-autodetect). Ex: extrait qui correspond en "
            "réalité aux pages 3-4 du livre complet -> --page-offset 2."
        ),
    )
    parser.add_argument(
        "--disable-page-autodetect",
        action="store_true",
        help=(
            "Désactive la détection automatique du numéro de page imprimé "
            "dans le contenu (activée par défaut). À utiliser seulement si "
            "cette détection produit de faux positifs sur un autre PDF que "
            "le dictionnaire Gourmantchéma de référence."
        ),
    )
    parser.add_argument(
        "--segmentation",
        default=None,
        choices=["pages", "regex"],
        help=(
            "Stratégie de segmentation : 'pages' (défaut, v2, robuste) ou "
            "'regex' (v1, réservée aux dictionnaires au format homogène connu)."
        ),
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Reprend un traitement interrompu en ignorant les blocs déjà traités avec succès.",
    )
    parser.add_argument(
        "--flush-every",
        type=int,
        default=25,
        help="Nombre de blocs traités entre deux écritures incrémentales du dataset.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=None,
        help="Nombre d'appels LLM en parallèle (défaut: settings.max_workers, ex. 6).",
    )
    parser.add_argument(
        "--log-level", default=settings.log_level, help="Niveau de log (DEBUG, INFO, WARNING, ERROR)."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Effectue uniquement l'extraction PDF et la segmentation, sans appeler le LLM.",
    )
    return parser.parse_args(argv)


def run(args: argparse.Namespace) -> int:
    output_csv = Path(args.output)
    output_dir = output_csv.parent
    output_dir.mkdir(parents=True, exist_ok=True)
    xlsx_name = output_csv.with_suffix(".xlsx").name
    parquet_name = output_csv.with_suffix(".parquet").name

    log_path = LOG_DIR / "pipeline.log"
    setup_logging(log_path, args.log_level)

    errors_path = LOG_DIR / "invalid_entries.json"
    progress_path = output_dir / f"{output_csv.stem}.progress.json"

    workers = args.workers or settings.max_workers
    segmentation = args.segmentation or settings.segmentation_strategy

    logger.info("=== Démarrage du pipeline ===")
    logger.info("Entrée: %s", args.input)
    logger.info("Sortie: %s", output_csv)
    logger.info("Fournisseur LLM: %s", args.provider or settings.default_provider)
    logger.info("Segmentation: %s | Workers parallèles: %d", segmentation, workers)
    if args.page_offset:
        logger.info(
            "Décalage de pagination actif : page 1 du fichier -> page %d "
            "dans la numérotation enregistrée (source_page).",
            1 + args.page_offset,
        )

    # 1. Extraction PDF -> blocs lexicaux
    logger.info("Étape 1/4 : extraction et segmentation du PDF...")
    # Choix de l'extracteur selon la configuration
    mode = get_extractor_mode()
    logger.info("Mode d'extraction: %s", mode)

    if mode == "two_column":
        blocks: List[LexicalBlock] = extract_lexical_blocks_two_column(
            args.input, start_page=args.start_page, end_page=args.end_page
        )
    else:
        blocks: List[LexicalBlock] = extract_lexical_blocks(
            args.input,
            start_page=args.start_page,
            end_page=args.end_page,
            page_offset=args.page_offset,
            auto_detect_printed_page=not args.disable_page_autodetect,
            segmentation=segmentation,
        )
    logger.info("%d blocs candidats détectés.", len(blocks))

    if args.dry_run:
        logger.info("Mode --dry-run activé : arrêt avant l'appel LLM.")
        return 0

    # 2. Reprise éventuelle
    tracker = ProgressTracker(progress_path)
    if args.resume:
        before = len(blocks)
        blocks = [b for b in blocks if not tracker.is_done(b.block_id)]
        logger.info(
            "Reprise activée : %d/%d blocs déjà traités, %d restants.",
            before - len(blocks),
            before,
            len(blocks),
        )

    # 3. Extraction LLM (parallèle) + validation qualité, par lots incrémentaux
    logger.info("Étape 2/4 : extraction LLM (structuration en JSON, %d worker(s))...", workers)
    cache = ExtractionCache()
    validator = QualityValidator(errors_path=errors_path, log_path=log_path)
    builder = DatasetBuilder(output_dir=output_dir)

    # Chaque thread possède son propre client HTTP (les SDK anthropic/openai/
    # google-generativeai sont thread-safe côté connexion, mais on préfère
    # un extracteur par thread pour éviter tout état partagé implicite).
    thread_local = threading.local()

    def get_extractor() -> LexicalLLMExtractor:
        if not hasattr(thread_local, "extractor"):
            thread_local.extractor = LexicalLLMExtractor(provider_name=args.provider, cache=cache)
        return thread_local.extractor

    write_lock = threading.Lock()
    pending_entries: List[SenseEntry] = []
    total_valid = 0
    total_errors = 0
    n_processed = 0
    n_total = len(blocks)

    def process(block: LexicalBlock):
        extractor = get_extractor()
        return block, extractor.extract_block(block)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(process, block): block for block in blocks}

        for future in as_completed(futures):
            block = futures[future]
            try:
                _, senses = future.result()
            except Exception as exc:
                logger.error("Échec définitif sur le bloc %s: %s", block.block_id, exc)
                with write_lock:
                    total_errors += 1
                    n_processed += 1
                continue

            raw_dicts = [s.model_dump() for s in senses]

            with write_lock:
                report = validator.validate_batch(raw_dicts)
                pending_entries.extend(report.valid_entries)
                total_valid += report.n_valid
                total_errors += report.n_issues

                tracker.mark_done(block.block_id)
                n_processed += 1

                if n_processed % args.flush_every == 0 or n_processed == n_total:
                    logger.info(
                        "Progression: %d/%d blocs traités (valides=%d, erreurs=%d). Écriture incrémentale...",
                        n_processed,
                        n_total,
                        total_valid,
                        total_errors,
                    )
                    if pending_entries:
                        builder.append(
                            pending_entries,
                            csv_name=output_csv.name,
                            xlsx_name=xlsx_name,
                            parquet_name=parquet_name,
                        )
                        pending_entries = []
                    tracker.save()

    # flush final (sécurité si le dernier lot n'était pas un multiple de flush-every)
    logger.info("Étape 3/4 : écriture finale du dataset...")
    if pending_entries:
        builder.append(
            pending_entries,
            csv_name=output_csv.name,
            xlsx_name=xlsx_name,
            parquet_name=parquet_name,
        )
    tracker.save()

    logger.info("Étape 4/4 : terminé.")
    logger.info(
        "Résumé final : %d blocs traités, %d entrées valides, %d entrées invalides/dupliquées.",
        n_processed,
        total_valid,
        total_errors,
    )
    logger.info("Dataset disponible : %s", output_csv)
    if total_errors:
        logger.info("Entrées à corriger : %s", errors_path)

    return 0


def main(argv: List[str] | None = None) -> int:
    args = parse_args(argv)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())