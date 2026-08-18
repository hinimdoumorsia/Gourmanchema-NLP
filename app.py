"""
app.py
======
Interface web minimale (Flask) pour lancer le pipeline d'extraction sans
passer par la ligne de commande :

- dépôt d'un PDF
- choix du fournisseur LLM et de la plage de pages
- lancement synchrone du pipeline (extraction -> LLM -> validation -> dataset)
- aperçu du résultat + téléchargement du CSV/XLSX

Lancement :
    python app.py
Puis ouvrir : http://127.0.0.1:5000
"""

from __future__ import annotations

import logging
import uuid
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_from_directory
from werkzeug.utils import secure_filename

from config import DATA_DIR, LOG_DIR, OUTPUT_DIR, settings
from src.cache import ExtractionCache
from src.dataset_builder import DatasetBuilder
from src.llm_extractor import LexicalLLMExtractor
from src.models import SenseEntry
from src.pdf_extractor import extract_lexical_blocks
from src.validator import QualityValidator

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger("webapp")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024  # 50 Mo max

ALLOWED_PROVIDERS = ["anthropic", "groq", "gemini", "openrouter"]


@app.route("/")
def index():
    configured = {p: settings.provider(p).is_configured for p in ALLOWED_PROVIDERS}
    return render_template(
        "index.html",
        providers=ALLOWED_PROVIDERS,
        configured=configured,
        default_provider=settings.default_provider,
    )


@app.route("/process", methods=["POST"])
def process():
    pdf_file = request.files.get("pdf_file")
    if not pdf_file or pdf_file.filename == "":
        return jsonify({"error": "Aucun fichier PDF fourni."}), 400
    if not pdf_file.filename.lower().endswith(".pdf"):
        return jsonify({"error": "Le fichier doit être un PDF (.pdf)."}), 400

    provider = request.form.get("provider") or settings.default_provider
    if provider not in ALLOWED_PROVIDERS:
        return jsonify({"error": f"Fournisseur inconnu: {provider}"}), 400

    provider_config = settings.provider(provider)
    if not provider_config.is_configured:
        return jsonify(
            {"error": f"Le fournisseur '{provider}' n'a pas de clé API configurée dans .env."}
        ), 400

    start_page = int(request.form.get("start_page") or 1)
    end_page_raw = request.form.get("end_page")
    end_page = int(end_page_raw) if end_page_raw else None

    # Sauvegarde du PDF uploadé, avec un préfixe unique pour éviter les collisions
    run_id = uuid.uuid4().hex[:8]
    safe_name = secure_filename(pdf_file.filename)
    pdf_path = DATA_DIR / f"{run_id}_{safe_name}"
    pdf_file.save(pdf_path)
    logger.info("PDF reçu: %s (run_id=%s)", pdf_path, run_id)

    try:
        result = run_pipeline(
            pdf_path=pdf_path,
            provider=provider,
            start_page=start_page,
            end_page=end_page,
            run_id=run_id,
        )
        return jsonify(result)
    except Exception as exc:
        logger.exception("Échec du traitement du PDF %s", pdf_path)
        return jsonify({"error": f"Erreur durant le traitement: {exc}"}), 500


def run_pipeline(pdf_path: Path, provider: str, start_page: int, end_page, run_id: str) -> dict:
    """Exécute le pipeline complet et retourne un résumé + aperçu tabulaire."""
    csv_name = f"dataset_{run_id}.csv"
    xlsx_name = f"dataset_{run_id}.xlsx"
    parquet_name = f"dataset_{run_id}.parquet"
    errors_path = LOG_DIR / f"invalid_entries_{run_id}.json"
    log_path = LOG_DIR / "webapp.log"

    blocks = extract_lexical_blocks(pdf_path, start_page=start_page, end_page=end_page)
    logger.info("%d blocs détectés pour le run %s", len(blocks), run_id)

    cache = ExtractionCache()
    extractor = LexicalLLMExtractor(provider_name=provider, cache=cache)
    validator = QualityValidator(errors_path=errors_path, log_path=log_path)
    builder = DatasetBuilder(output_dir=OUTPUT_DIR)

    all_valid: list[SenseEntry] = []
    total_issues = 0
    block_errors = []

    for block in blocks:
        try:
            senses = extractor.extract_block(block)
        except Exception as exc:
            block_errors.append({"block_id": block.block_id, "error": str(exc)})
            continue
        raw_dicts = [s.model_dump() for s in senses]
        report = validator.validate_batch(raw_dicts)
        all_valid.extend(report.valid_entries)
        total_issues += report.n_issues

    df = builder.build(all_valid, csv_name=csv_name, xlsx_name=xlsx_name, parquet_name=parquet_name)

    preview = df.head(50).to_dict(orient="records")

    return {
        "run_id": run_id,
        "n_blocks": len(blocks),
        "n_valid_entries": len(all_valid),
        "n_issues": total_issues,
        "n_block_errors": len(block_errors),
        "block_errors": block_errors,
        "csv_download": f"/download/{csv_name}",
        "xlsx_download": f"/download/{xlsx_name}",
        "parquet_download": f"/download/{parquet_name}",
        "columns": list(df.columns),
        "preview_rows": preview,
        "total_rows": len(df),
    }


@app.route("/download/<path:filename>")
def download(filename: str):
    return send_from_directory(OUTPUT_DIR, filename, as_attachment=True)


if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)