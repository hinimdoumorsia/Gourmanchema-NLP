"""
llm_extractor.py
=================
Envoie chaque bloc de texte brut (issu de pdf_extractor) à un LLM pour
le structurer en JSON strict, conforme au schéma models.SenseEntry.

Points clés :
- Prompt strict interdisant toute invention de traduction.
- Support multi-fournisseurs : Anthropic (Claude), Groq, Gemini —
  chacun encapsulé derrière une interface commune `LLMClient`.
- Cache systématique (via cache.ExtractionCache) pour ne jamais repayer
  un bloc déjà traité.
- Retries avec backoff exponentiel sur erreurs réseau / rate limit.
- Parsing JSON tolérant (extraction du premier bloc JSON valide même si
  le modèle a ajouté du texte parasite autour, malgré la consigne).
"""

from __future__ import annotations

import json
import logging
import re
import time
from abc import ABC, abstractmethod
from typing import List, Optional

from pydantic import ValidationError

from config import LLMProviderConfig, settings
from src.cache import ExtractionCache
from src.models import SenseEntry
from src.pdf_extractor import LexicalBlock

logger = logging.getLogger("llm_extractor")

PROMPT_VERSION = "v2"

SYSTEM_PROMPT = """Tu es un lexicographe assistant spécialisé dans le \
Gourmantchéma (langue Gur parlée au Burkina Faso, au Niger, au Togo et au Bénin), \
le français et l'anglais.

TÂCHE : à partir d'un extrait brut de dictionnaire (issu d'un scan/PDF, donc \
potentiellement bruité), produis une structuration JSON de la ou des entrées \
lexicales présentes.

RÈGLES ABSOLUES (violation = réponse invalide) :
1. N'INVENTE JAMAIS une traduction. Si une traduction française ou anglaise \
n'est pas présente explicitement dans le texte source, laisse le champ \
correspondant vide ("").
2. Conserve EXACTEMENT les accents, tons et caractères spéciaux du \
Gourmantchéma (ex: à, á, è, é, ŋ, ɲ, ɛ, ɔ, ʼ, diacritiques tonals). \
Ne les normalise pas, ne les supprime pas.
3. Si un mot a plusieurs sens distincts, crée une entrée séparée dans la \
liste "senses" pour CHAQUE sens, avec un sense_id incrémental (1, 2, 3...).
4. Conserve tous les exemples d'usage en Gourmantchéma associés à un sens, \
avec leurs traductions françaises et anglaises si présentes (sinon "").
5. Ne résume pas, ne reformule pas le contenu : retranscris fidèlement.
6. Si le texte fourni est illisible, incomplet, ou ne contient aucune \
entrée lexicale exploitable, retourne une liste "senses" vide : []
7. RÉPONDS UNIQUEMENT AVEC DU JSON VALIDE. Aucun texte avant ou après. \
Aucun bloc markdown (pas de ```json). Juste l'objet JSON brut.

CONVENTIONS DU DICTIONNAIRE SOURCE (à respecter pour bien structurer) :
- Chaque entrée commence par le lemme gourmantchéma. Un chiffre collé au \
lemme (ex: "à1", "álì2") est un numéro d'homonyme : mets le lemme SANS le \
chiffre dans "lemma" (ex: "à") et ajoute "homonyme 1" dans "grammar_notes".
- Les étiquettes qui suivent le lemme, comme "yèli.", "yènàali.", "déf.", \
"interjection.", "Adverbe.", "Adjectif.", "auxiliaire.", "interrogatif.", \
"expression." indiquent la catégorie grammaticale : recopie-les telles \
quelles dans "pos".
- "genre: ...", "Pluriel: ...", "Mot de base: ...", "variante: ...", \
"Emprunt: ...", "Catégorie : ..." sont des informations grammaticales ou \
d'origine : recopie-les dans "grammar_notes".
- "synonyme: mot1, mot2." donne la liste "synonyms" (un élément par mot).
- Des sens numérotés "1 •", "2 •" dans une même entrée = plusieurs sens : \
crée une entrée par sens avec sense_id 1, 2, ...
- Les traductions suivent le schéma "français; anglais" \
(ex: "coupe-coupe, machette; cutlass, machete") : la partie avant le \
point-virgule va dans "french", celle après dans "english".
- Chaque exemple d'usage suit le schéma : phrase gourmantchéma, puis sa \
traduction française, puis sa traduction anglaise.
- Ignore les restes d'en-tête de page : dates (ex: 16/03/2021), numéros \
de page isolés, repères de section (ex: "A - a"), et lemmes-guides isolés \
sans définition en tout début de bloc.

FORMAT DE SORTIE ATTENDU (respecte strictement les noms de champs) :
{
  "senses": [
    {
      "lemma": "string",
      "sense_id": 1,
      "pos": "string (ex: nom, verbe, adjectif, ou vide si inconnu)",
      "type": "definition",
      "gourmantchema": "string (le lemme ou sa forme canonique)",
      "french": "string ou vide",
      "english": "string ou vide",
      "grammar_notes": "string ou vide (genre, classe nominale, pluriel...)",
      "synonyms": ["string", ...],
      "examples": [
        {"gourmantchema": "string", "french": "string ou vide", "english": "string ou vide"}
      ]
    }
  ]
}
"""

USER_PROMPT_TEMPLATE = """Voici un extrait brut du dictionnaire \
(page {page_number}, bloc {block_id}) :

---
{block_text}
---

Structure cet extrait en JSON selon le format défini, en respectant \
strictement toutes les règles."""


# ---------------------------------------------------------------------------
# Interface commune des clients LLM
# ---------------------------------------------------------------------------
class LLMClient(ABC):
    def __init__(self, config: LLMProviderConfig):
        self.config = config

    @abstractmethod
    def complete(self, system_prompt: str, user_prompt: str) -> str:
        """Retourne le texte brut de la réponse du modèle."""
        raise NotImplementedError


class AnthropicClient(LLMClient):
    def __init__(self, config: LLMProviderConfig):
        super().__init__(config)
        import anthropic

        self._client = anthropic.Anthropic(api_key=config.api_key, timeout=config.timeout)

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        response = self._client.messages.create(
            model=self.config.model,
            max_tokens=self.config.max_tokens,
            temperature=self.config.temperature,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        parts = [b.text for b in response.content if getattr(b, "type", None) == "text"]
        return "".join(parts)


class GroqClient(LLMClient):
    """Groq expose une API compatible OpenAI."""

    def __init__(self, config: LLMProviderConfig):
        super().__init__(config)
        from openai import OpenAI

        self._client = OpenAI(api_key=config.api_key, base_url=config.base_url, timeout=config.timeout)

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        response = self._client.chat.completions.create(
            model=self.config.model,
            max_tokens=self.config.max_tokens,
            temperature=self.config.temperature,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        return response.choices[0].message.content or ""


class GeminiClient(LLMClient):
    def __init__(self, config: LLMProviderConfig):
        super().__init__(config)
        import google.generativeai as genai

        genai.configure(api_key=config.api_key)
        self._model = genai.GenerativeModel(
            model_name=config.model, system_instruction=SYSTEM_PROMPT
        )

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        # system_prompt déjà injecté à la construction du modèle
        response = self._model.generate_content(
            user_prompt,
            generation_config={
                "temperature": self.config.temperature,
                "max_output_tokens": self.config.max_tokens,
            },
        )
        return response.text or ""


def build_client(provider_name: Optional[str] = None) -> LLMClient:
    config = settings.provider(provider_name)
    if not config.is_configured:
        raise RuntimeError(
            f"Le fournisseur '{config.name}' n'est pas configuré "
            f"(clé API manquante dans .env)."
        )
    mapping = {
        "anthropic": AnthropicClient,
        "groq": GroqClient,
        "gemini": GeminiClient,
    }
    cls = mapping[config.name]
    return cls(config)


# ---------------------------------------------------------------------------
# Parsing JSON tolérant
# ---------------------------------------------------------------------------
_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)


def _extract_json(raw_text: str) -> dict:
    raw_text = raw_text.strip()
    # retire d'éventuelles balises markdown que le modèle aurait ajoutées
    raw_text = re.sub(r"^```(json)?", "", raw_text).strip()
    raw_text = re.sub(r"```$", "", raw_text).strip()
    try:
        return json.loads(raw_text)
    except json.JSONDecodeError:
        match = _JSON_BLOCK_RE.search(raw_text)
        if not match:
            raise
        return json.loads(match.group(0))


# ---------------------------------------------------------------------------
# Extracteur haut niveau, avec cache + retries
# ---------------------------------------------------------------------------
class LexicalLLMExtractor:
    def __init__(
        self,
        provider_name: Optional[str] = None,
        cache: Optional[ExtractionCache] = None,
        max_retries: Optional[int] = None,
        retry_backoff: Optional[float] = None,
        request_delay: Optional[float] = None,
    ):
        self.provider_name = (provider_name or settings.default_provider).lower()
        self.config = settings.provider(self.provider_name)
        self.client = build_client(self.provider_name)
        self.cache = cache or ExtractionCache()
        self.max_retries = max_retries if max_retries is not None else settings.max_retries
        self.retry_backoff = (
            retry_backoff if retry_backoff is not None else settings.retry_backoff_seconds
        )
        self.request_delay = (
            request_delay if request_delay is not None else settings.request_delay_seconds
        )

    def extract_block(self, block: LexicalBlock) -> List[SenseEntry]:
        """
        Retourne la liste des SenseEntry valides extraites d'un bloc, en
        utilisant le cache si disponible.

        Important : la validation est faite SENS PAR SENS. Si le LLM
        retourne 5 sens dont 1 est mal formé, on récupère quand même les
        4 sens valides au lieu de perdre tout le bloc. Les sens rejetés
        sont journalisés (voir _to_senses) pour permettre un diagnostic,
        mais ne provoquent plus de retry ni de perte du bloc entier.

        Seules les erreurs de bas niveau (réseau, JSON totalement
        illisible) déclenchent un retry ; une réponse JSON valide dont
        certains sens sont mal formés est traitée immédiatement, sans
        retry, car reformuler la même requête ne change généralement pas
        le comportement du modèle sur ce point précis.
        """
        cache_key = self.cache.make_key(
            self.provider_name, self.config.model, PROMPT_VERSION, block.raw_text
        )
        cached = self.cache.get(cache_key)
        if cached is not None:
            logger.debug("Cache hit pour bloc %s", block.block_id)
            return self._to_senses(cached, block)

        user_prompt = USER_PROMPT_TEMPLATE.format(
            page_number=block.page_number,
            block_id=block.block_id,
            block_text=block.raw_text,
        )

        last_exc: Optional[Exception] = None
        for attempt in range(1, self.max_retries + 1):
            try:
                raw = self.client.complete(SYSTEM_PROMPT, user_prompt)
                parsed = _extract_json(raw)
            except json.JSONDecodeError as exc:
                # JSON totalement illisible : ça vaut la peine de retenter,
                # le modèle peut produire une sortie différente.
                last_exc = exc
                logger.warning(
                    "Bloc %s: JSON illisible (tentative %d/%d): %s",
                    block.block_id,
                    attempt,
                    self.max_retries,
                    exc,
                )
                time.sleep(self.retry_backoff * (2 ** (attempt - 1)))
                continue
            except Exception as exc:  # erreurs réseau / API / rate limit
                last_exc = exc
                logger.warning(
                    "Bloc %s: erreur API (tentative %d/%d): %s",
                    block.block_id,
                    attempt,
                    self.max_retries,
                    exc,
                )
                time.sleep(self.retry_backoff * (2 ** (attempt - 1)))
                continue

            # JSON valide obtenu : on cache le brut (même si certains sens
            # sont mal formés, ça évite de repayer l'appel) puis on
            # valide sens par sens sans retry.
            self.cache.set(cache_key, parsed)
            senses = self._to_senses(parsed, block)
            if self.request_delay:
                time.sleep(self.request_delay)
            return senses

        raise RuntimeError(
            f"Échec définitif d'extraction du bloc {block.block_id} "
            f"après {self.max_retries} tentatives (erreur réseau/JSON): {last_exc}"
        )

    @staticmethod
    def _to_senses(parsed: dict, block: LexicalBlock) -> List[SenseEntry]:
        """
        Valide chaque sens individuellement. Un sens mal formé est
        journalisé et ignoré ; il ne fait pas échouer les autres sens du
        même bloc.
        """
        raw_senses = parsed.get("senses", []) if isinstance(parsed, dict) else []
        if not isinstance(raw_senses, list):
            logger.warning(
                "Bloc %s: champ 'senses' inattendu (type %s), ignoré.",
                block.block_id,
                type(raw_senses).__name__,
            )
            return []

        valid_senses: List[SenseEntry] = []
        for i, raw_sense in enumerate(raw_senses):
            try:
                entry = SenseEntry.model_validate(raw_sense)
            except ValidationError as exc:
                logger.warning(
                    "Bloc %s: sens #%d rejeté (%s): %s",
                    block.block_id,
                    i,
                    raw_sense.get("lemma", "?") if isinstance(raw_sense, dict) else "?",
                    exc.errors()[0].get("msg", str(exc)) if exc.errors() else str(exc),
                )
                continue
            if entry.source_page is None:
                entry.source_page = block.page_number
            valid_senses.append(entry)
        return valid_senses