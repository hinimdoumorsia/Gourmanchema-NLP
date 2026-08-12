import os
import json
import re
from pathlib import Path
from flask import Flask, request, jsonify, render_template, send_file
from flask_cors import CORS
from dotenv import load_dotenv
import pandas as pd
from werkzeug.utils import secure_filename

# Importer vos services backend
from backend.services.pdf_extractor import PDFExtractor, TesseractOCREngine
from backend.services.cleaner import clean_text
from backend.services.segmenter import segment_text

# Charger les variables d'environnement
load_dotenv()

app = Flask(__name__)
CORS(app)

# Configuration
UPLOAD_FOLDER = Path("uploads")
OUTPUT_FOLDER = Path("outputs")
UPLOAD_FOLDER.mkdir(exist_ok=True)
OUTPUT_FOLDER.mkdir(exist_ok=True)

app.config['UPLOAD_FOLDER'] = str(UPLOAD_FOLDER)
app.config['MAX_CONTENT_LENGTH'] = 100 * 1024 * 1024  # 100MB

# ============================================
# ROTATEUR DE CLÉS API
# ============================================
class APIKeyRotator:
    """Gère la rotation des clés API pour éviter les limites de taux"""
    
    def __init__(self, env_var: str = "GROQ_API_KEYS"):
        keys_str = os.getenv(env_var, "")
        self.keys = [k.strip() for k in keys_str.split(',') if k.strip()]
        self.current_index = 0
        self.failed_keys = set()
        
        if not self.keys:
            # Fallback: essayer GROQ_API_KEY
            fallback = os.getenv("GROQ_API_KEY")
            if fallback:
                self.keys = [fallback]
        
        print(f"🔑 {len(self.keys)} clés API chargées")
    
    def get_next_key(self) -> str:
        """Retourne la prochaine clé disponible"""
        if not self.keys:
            raise ValueError("Aucune clé API configurée")
        
        # Essayer les clés non échouées d'abord
        available = [k for k in self.keys if k not in self.failed_keys]
        if not available:
            # Si toutes les clés ont échoué, réinitialiser
            self.failed_keys.clear()
            available = self.keys
        
        # Round-robin
        key = available[self.current_index % len(available)]
        self.current_index += 1
        return key
    
    def mark_failed(self, key: str):
        """Marque une clé comme ayant échoué"""
        self.failed_keys.add(key)
        print(f"⚠️ Clé marquée comme échouée: {key[:20]}...")

# Initialiser le rotateur
key_rotator = APIKeyRotator()

# ============================================
# STRUCTURATION AVEC LLM ET ROTATION DE CLÉS
# ============================================
def structurer_avec_llm_force(entry_text: str, provider: str = "groq") -> dict:
    """
    Utilise le LLM avec rotation de clés pour structurer
    """
    print(f"   🔍 Structuration LLM: {entry_text[:50]}...")
    
    for attempt in range(3):  # 3 tentatives
        try:
            key = key_rotator.get_next_key()
            print(f"   🔑 Tentative {attempt+1}, clé: {key[:20]}...")
            
            if provider == "groq":
                from groq import Groq
                client = Groq(api_key=key)
                model = os.getenv("LLM_MODEL", "mixtral-8x7b-32768")
            elif provider == "openai":
                from openai import OpenAI
                client = OpenAI(api_key=key)
                model = "gpt-4"
            elif provider == "mistral":
                from mistralai import Mistral
                client = Mistral(api_key=key)
                model = "mistral-large-latest"
            elif provider == "anthropic":
                import anthropic
                client = anthropic.Anthropic(api_key=key)
                model = "claude-3-opus-20240229"
            else:
                return {"gourmanchema": "", "francais": "", "error": "Provider non supporté"}
            
            prompt = f"""
Analyse cette entrée de dictionnaire gourmanchema-français.

Entrée brute: {entry_text}

EXTRACTION STRICTE:
1. gourmanchema = le mot principal en gourmanchema (UNIQUEMENT le lemme)
2. francais = la traduction principale en français (UNIQUEMENT la traduction)

RÈGLES:
- Si plusieurs sens, prends le PREMIER sens
- Ignore les catégories grammaticales (n, v, pr, etc.)
- Ignore les exemples (tout ce qui est après ":")
- Ignore les métadonnées entre crochets []
- Ignore les slashs et variantes (/)

Réponds UNIQUEMENT au format JSON:
{{"gourmanchema": "mot principal", "francais": "traduction principale"}}
"""
            
            response = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2,
                max_tokens=150
            )
            
            result = response.choices[0].message.content
            print(f"   ✅ Réponse LLM reçue")
            
            # Extraire le JSON
            json_match = re.search(r'\{.*\}', result, re.DOTALL)
            if json_match:
                data = json.loads(json_match.group())
                return {
                    "gourmanchema": data.get("gourmanchema", "").strip(),
                    "francais": data.get("francais", "").strip(),
                    "error": None
                }
            else:
                return {"gourmanchema": "", "francais": "", "error": "Pas de JSON dans la réponse"}
                
        except Exception as e:
            error_msg = str(e)
            print(f"   ❌ Erreur avec la clé: {error_msg[:100]}")
            
            # Marquer la clé comme échouée si erreur d'authentification
            if "401" in error_msg or "authentication" in error_msg.lower() or "invalid" in error_msg.lower() or "api key" in error_msg.lower():
                key_rotator.mark_failed(key)
                print(f"   🔄 Changement de clé...")
                continue
            else:
                # Autre erreur, on réessaie avec une autre clé
                key_rotator.mark_failed(key)
                continue
    
    # Toutes les tentatives ont échoué
    return {"gourmanchema": "", "francais": "", "error": "Toutes les clés ont échoué"}

# ============================================
# VÉRIFICATION DES CLÉS API
# ============================================
def get_configured_providers():
    providers = {
        "groq": bool(os.getenv("GROQ_API_KEYS") or os.getenv("GROQ_API_KEY")),
        "openai": bool(os.getenv("OPENAI_API_KEY")),
        "anthropic": bool(os.getenv("ANTHROPIC_API_KEY")),
        "mistral": bool(os.getenv("MISTRAL_API_KEY")),
        "openrouter": bool(os.getenv("OPENROUTER_API_KEY")),
        "cohere": bool(os.getenv("COHERE_API_KEY")),
    }
    return providers

# ============================================
# ROUTES
# ============================================

@app.route("/")
def index():
    providers = ["groq", "openai", "anthropic", "mistral", "openrouter", "cohere"]
    configured = get_configured_providers()
    default_provider = os.getenv("LLM_PROVIDER", "groq")
    return render_template(
        "index.html",
        providers=providers,
        configured=configured,
        default_provider=default_provider
    )

@app.route("/process", methods=["POST"])
def process_pdf():
    try:
        # 1. Récupérer le fichier
        if 'pdf_file' not in request.files:
            return jsonify({"error": "Aucun fichier PDF fourni"}), 400
        
        file = request.files['pdf_file']
        if file.filename == '':
            return jsonify({"error": "Nom de fichier vide"}), 400
        
        if not file.filename.endswith('.pdf'):
            return jsonify({"error": "Le fichier doit être un PDF"}), 400
        
        # 2. Sauvegarder
        filename = secure_filename(file.filename)
        pdf_path = UPLOAD_FOLDER / filename
        file.save(pdf_path)
        
        # 3. Paramètres
        provider = request.form.get('provider', 'groq')
        use_llm = request.form.get('use_llm', 'true') == 'true'
        
        print(f"\n{'='*60}")
        print(f"🚀 TRAITEMENT DU PDF: {filename}")
        print(f"   Provider: {provider}")
        print(f"   LLM activé: {use_llm}")
        print(f"{'='*60}\n")
        
        # 4. Extraire le texte
        print("📖 Étape 1: Extraction du PDF...")
        extractor = PDFExtractor(
            min_chars_per_page=20,
            ocr_engine=TesseractOCREngine(lang="fra"),
            ocr_dpi=300
        )
        analysis = extractor.analyze(str(pdf_path))
        print(f"   ✅ {analysis.total_pages} pages extraites")
        
        # 5. Nettoyer
        print("🧹 Étape 2: Nettoyage du texte...")
        cleaned_text, report = clean_text(analysis.full_text)
        print(f"   ✅ Texte nettoyé")
        
        # 6. Segmenter
        print("✂️ Étape 3: Segmentation des entrées...")
        entries = segment_text(cleaned_text)
        print(f"   ✅ {len(entries)} entrées candidates")
        
        # 7. Structurer AVEC ou SANS LLM
        print(f"\n📊 Étape 4: Structuration des données...")
        structured_data = []
        llm_errors = 0
        llm_success = 0
        
        if use_llm and provider in ["groq", "openai", "anthropic", "mistral"]:
            print(f"   🤖 Utilisation du LLM ({provider}) avec {key_rotator.__class__.__name__}...")
            
            for i, entry in enumerate(entries):
                print(f"   [{i+1}/{len(entries)}] Traitement: {entry.raw_text[:60]}...")
                
                result = structurer_avec_llm_force(entry.raw_text, provider)
                
                if result.get("error"):
                    llm_errors += 1
                    print(f"      ⚠️ Erreur: {result['error']}")
                    # Fallback : extraction simple
                    parts = entry.raw_text.split(';', 1)
                    structured_data.append({
                        "gourmanchema": parts[0].strip() if parts else "",
                        "francais": parts[1].strip() if len(parts) > 1 else "",
                        "entry_id": entry.entry_id,
                        "page": entry.page_number,
                        "source": "llm_error"
                    })
                else:
                    llm_success += 1
                    structured_data.append({
                        "gourmanchema": result["gourmanchema"],
                        "francais": result["francais"],
                        "entry_id": entry.entry_id,
                        "page": entry.page_number,
                        "source": "llm"
                    })
                    print(f"      ✅ → {result['gourmanchema']} | {result['francais']}")
        else:
            print(f"   📊 Extraction simple (sans LLM)...")
            for entry in entries:
                parts = entry.raw_text.split(';', 1)
                structured_data.append({
                    "gourmanchema": parts[0].strip() if parts else "",
                    "francais": parts[1].strip() if len(parts) > 1 else "",
                    "entry_id": entry.entry_id,
                    "page": entry.page_number,
                    "source": "native"
                })
        
        print(f"\n   ✅ {llm_success} entrées structurées avec LLM")
        print(f"   ⚠️ {llm_errors} entrées en fallback (erreur LLM)")
        
        # 8. Générer les fichiers
        df = pd.DataFrame(structured_data)
        
        cols = ["gourmanchema", "francais"] + [c for c in df.columns if c not in ["gourmanchema", "francais"]]
        df = df[cols]
        
        csv_path = OUTPUT_FOLDER / "dictionnaire_gourmanchema_francais.csv"
        df.to_csv(csv_path, index=False, encoding='utf-8-sig')
        
        xlsx_path = OUTPUT_FOLDER / "dictionnaire_gourmanchema_francais.xlsx"
        df.to_excel(xlsx_path, index=False, engine='openpyxl')
        
        json_path = OUTPUT_FOLDER / "dictionnaire_gourmanchema_francais.json"
        json_data = df[["gourmanchema", "francais"]].to_dict(orient='records')
        with open(json_path, 'w', encoding='utf-8') as f:
            json.dump(json_data, f, ensure_ascii=False, indent=2)
        
        # 9. Réponse
        response = {
            "n_blocks": len(entries),
            "n_valid_entries": len([d for d in structured_data if d["gourmanchema"] and d["francais"]]),
            "n_issues": len(report.anomalies) if report.anomalies else 0,
            "n_block_errors": llm_errors,
            "columns": list(df.columns),
            "total_rows": len(df),
            "preview_rows": df.head(10).to_dict(orient='records'),
            "csv_download": "/download/csv",
            "xlsx_download": "/download/xlsx",
            "json_download": "/download/json",
            "provider_used": provider,
            "llm_used": use_llm,
            "llm_errors": llm_errors,
            "llm_success": llm_success,
            "message": f"✅ {len(df)} entrées - {llm_success} LLM, {llm_errors} fallback"
        }
        
        return jsonify(response)
        
    except Exception as e:
        print(f"❌ Erreur: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

@app.route("/download/csv")
def download_csv():
    csv_path = OUTPUT_FOLDER / "dictionnaire_gourmanchema_francais.csv"
    if csv_path.exists():
        return send_file(csv_path, as_attachment=True, download_name="dictionnaire_gourmanchema_francais.csv")
    return jsonify({"error": "Fichier non trouvé"}), 404

@app.route("/download/xlsx")
def download_xlsx():
    xlsx_path = OUTPUT_FOLDER / "dictionnaire_gourmanchema_francais.xlsx"
    if xlsx_path.exists():
        return send_file(xlsx_path, as_attachment=True, download_name="dictionnaire_gourmanchema_francais.xlsx")
    return jsonify({"error": "Fichier non trouvé"}), 404

@app.route("/download/json")
def download_json():
    json_path = OUTPUT_FOLDER / "dictionnaire_gourmanchema_francais.json"
    if json_path.exists():
        return send_file(json_path, as_attachment=True, download_name="dictionnaire_gourmanchema_francais.json")
    return jsonify({"error": "Fichier non trouvé"}), 404

# ============================================
# LANCEMENT
# ============================================

if __name__ == "__main__":
    print("=" * 50)
    print("🚀 SERVEUR D'EXTRACTION LEXICALE AVEC LLM")
    print("=" * 50)
    
    configured = get_configured_providers()
    print("\n🔑 Fournisseurs configurés:")
    for provider, is_configured in configured.items():
        status = "✅" if is_configured else "❌"
        print(f"   {status} {provider}")
    
    print(f"\n🔑 Clés GROQ chargées: {len(key_rotator.keys)}")
    
    print("\n🌐 Serveur démarré sur: http://localhost:5000")
    print("=" * 50)
    
    app.run(debug=True, host='0.0.0.0', port=5000)