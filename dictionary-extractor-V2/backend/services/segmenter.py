"""
segmenter.py

Etape de segmentation : decoupe le texte nettoye en "entrees candidates"
avant envoi au LLM.

Hypothese fondamentale du corpus (verifiee sur l'extrait de reference) :
- Une entree correspond generalement a une ligne visuelle qui commence par
  un lemme suivi de ';'.
- Une entree peut deborder sur la ou les lignes suivantes quand celles-ci
  NE commencent PAS par un nouveau lemme suivi de ';' (renvoi, suite
  d'exemple, complement).
- Les blocs sont separes par des lignes vides, mais un bloc peut contenir
  plusieurs entrees (ex: les nombreux sens de "a" ou de "acika" collés
  sans ligne vide entre eux).
- Les en-tetes de section alphabetique ("A", "B", ...) sont des lignes
  isolees d'une seule lettre majuscule : ce sont des metadonnees de mise
  en page, pas des entrees, et sont filtrees en amont.

Ce module ne fait AUCUNE interpretation semantique des champs (categorie,
traduction, exemple...) : c'est le role du LLM en aval. Il se contente de
determiner les frontieres d'entrees.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

SECTION_HEADER_RE = re.compile(r"^[A-ZÀÁÂÄÈÉÊËÌÍÎÏÒÓÔÖÙÚÛÜÑ]$")
PAGE_MARKER_RE = re.compile(r"<<<PAGE (\d+)>>>")

MAX_LEMMA_SEGMENT_LEN = 80


@dataclass
class RawEntry:
    entry_id: str
    raw_text: str
    page_number: int | None
    line_start: int


def _looks_like_entry_start(line: str) -> bool:
    """
    Heuristique : une ligne demarre une nouvelle entree si elle contient un
    ';' et que le segment avant ce premier ';' :
    - ne contient pas de ':' (les ':' introduisent des exemples traduits,
      jamais un lemme) ;
    - a une longueur raisonnable (evite de confondre une longue phrase
      d'exemple qui contiendrait un ';' avec un lemme) ;
    - n'est pas vide une fois nettoyee.

    Cette heuristique est volontairement permissive : en cas de doute, on
    cree une frontiere d'entree candidate plutot que de fusionner a tort
    deux entrees distinctes. Le LLM et le validateur en aval peuvent encore
    corriger un decoupage trop agressif.
    """
    stripped = line.strip()
    if not stripped:
        return False
    if ";" not in stripped:
        return False

    before_semicolon = stripped.split(";", 1)[0]

    if ":" in before_semicolon:
        return False
    if len(before_semicolon) == 0 or len(before_semicolon) > MAX_LEMMA_SEGMENT_LEN:
        return False
    if before_semicolon.strip().isdigit():
        return False

    return True


def _split_into_pages(text: str) -> list[tuple[int | None, str]]:
    """Coupe le texte marque par pdf_extractor en (numero_page, contenu)."""
    matches = list(PAGE_MARKER_RE.finditer(text))
    if not matches:
        return [(None, text)]

    chunks: list[tuple[int | None, str]] = []
    for idx, m in enumerate(matches):
        page_num = int(m.group(1))
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        chunks.append((page_num, text[start:end]))
    return chunks


def segment_text(text: str, id_prefix: str = "entry") -> list[RawEntry]:
    """
    Decoupe le texte complet (potentiellement multi-pages, marque par
    <<<PAGE n>>>) en une liste d'entrees candidates.
    """
    entries: list[RawEntry] = []
    counter = 0

    for page_number, page_text in _split_into_pages(text):
        lines = page_text.split("\n")

        current_lines: list[str] = []
        current_start_line = 0

        def flush(end_idx: int) -> None:
            nonlocal counter
            if not current_lines:
                return
            joined = " ".join(l.strip() for l in current_lines if l.strip())
            if not joined:
                return
            counter += 1
            entries.append(
                RawEntry(
                    entry_id=f"{id_prefix}_{counter:05d}",
                    raw_text=joined,
                    page_number=page_number,
                    line_start=current_start_line,
                )
            )

        for i, line in enumerate(lines):
            stripped = line.strip()

            if not stripped:
                continue
            if SECTION_HEADER_RE.match(stripped):
                continue

            if _looks_like_entry_start(stripped):
                # nouvelle entree : on cloture la precedente
                flush(i)
                current_lines = [stripped]
                current_start_line = i
            else:
                # continuation de l'entree courante (renvoi, suite d'exemple)
                if current_lines:
                    current_lines.append(stripped)
                # si aucune entree n'est en cours (ex: ligne isolee en debut
                # de bloc qui ne ressemble a rien de connu), on l'ignore
                # plutot que de creer une entree orpheline peu fiable.

        flush(len(lines))

    return entries


def structurer_avec_llm(entries: list[RawEntry], provider: str = "groq") -> list[dict]:
    """
    Utilise le LLM pour structurer chaque entrée en gourmanchema et français.
    """
    import os
    import json
    import re
    
    # Initialiser le client LLM
    if provider == "groq":
        from groq import Groq
        client = Groq(api_key=os.getenv("GROQ_API_KEY"))
        model = os.getenv("LLM_MODEL", "mixtral-8x7b-32768")
    elif provider == "openai":
        from openai import OpenAI
        client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        model = "gpt-4"
    elif provider == "mistral":
        from mistralai import Mistral
        client = Mistral(api_key=os.getenv("MISTRAL_API_KEY"))
        model = "mistral-large-latest"
    elif provider == "anthropic":
        import anthropic
        client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
        model = "claude-3-opus-20240229"
    else:
        # Fallback : extraction simple
        return extraction_simple(entries)
    
    results = []
    total = len(entries)
    
    for i, entry in enumerate(entries):
        print(f"   Structuration {i+1}/{total}...")
        
        prompt = f"""
Analyse cette entrée de dictionnaire gourmanchema-français.

Entrée brute: {entry.raw_text}

Instructions:
1. Extrais le mot principal en gourmanchema (le lemme)
2. Extrais la traduction principale en français
3. Ignore les catégories grammaticales (n, v, pr, etc.)
4. Ignore les exemples
5. Ignore les métadonnées

Réponds UNIQUEMENT au format JSON:
{{"gourmanchema": "mot en gourmanchema", "francais": "traduction en français"}}
"""
        
        try:
            if provider in ["groq", "openai", "mistral"]:
                response = client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.3,
                    max_tokens=150
                )
                result = response.choices[0].message.content
                
            elif provider == "anthropic":
                response = client.messages.create(
                    model=model,
                    max_tokens=150,
                    messages=[{"role": "user", "content": prompt}]
                )
                result = response.content[0].text
            else:
                result = ""
            
            # Extraire le JSON
            json_match = re.search(r'\{.*\}', result, re.DOTALL)
            if json_match:
                data = json.loads(json_match.group())
                results.append({
                    "entry_id": entry.entry_id,
                    "gourmanchema": data.get("gourmanchema", "").strip(),
                    "francais": data.get("francais", "").strip(),
                    "page": entry.page_number,
                    "source": "llm"
                })
            else:
                # Fallback
                results.append(extraire_simple(entry))
                
        except Exception as e:
            print(f"   ❌ Erreur: {e}")
            results.append(extraire_simple(entry))
    
    return results


def extraire_simple(entry: RawEntry) -> dict:
    """Extraction simple sans LLM (fallback)"""
    parts = entry.raw_text.split(';', 1)
    gourmanchema = parts[0].strip() if parts else ""
    francais = parts[1].strip() if len(parts) > 1 else ""
    return {
        "entry_id": entry.entry_id,
        "gourmanchema": gourmanchema,
        "francais": francais,
        "page": entry.page_number,
        "source": "native"
    }


def extraction_simple(entries: list[RawEntry]) -> list[dict]:
    """Extraction simple pour tout le lot"""
    return [extraire_simple(e) for e in entries]


if __name__ == "__main__":
    import sys
    from pathlib import Path

    path = sys.argv[1] if len(sys.argv) > 1 else None
    if not path:
        print("Usage: python segmenter.py <chemin_txt>")
        sys.exit(1)

    raw = Path(path).read_text(encoding="utf-8")
    result = segment_text(raw)
    print(f"{len(result)} entrees candidates trouvees\n")
    for e in result[:15]:
        print(f"[{e.entry_id}] {e.raw_text}")