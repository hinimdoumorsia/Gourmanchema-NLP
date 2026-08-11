"""
llm_extractor.py
=================
Envoie chaque bloc de texte brut (issu de pdf_extractor) à un LLM pour
le structurer en JSON strict, conforme au schéma models.SenseEntry.

Points clés :
- Prompt strict interdisant toute invention de traduction.
- Support multi-fournisseurs : Anthropic (Claude), Groq, Gemini, OpenRouter, Mistral —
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

PROMPT_VERSION = "v3"  # v3 : corrige sens multiples / grammar_notes tronqué /
# parenthèses coupées / variantes perdues -- voir règles 3, 10-13 et le
# rapport d'audit qui a motivé ces changements (60,9% de précision avant)

SYSTEM_PROMPT = """Tu es un lexicographe assistant spécialisé dans le \
Gourmantchéma (langue Gur parlée au Burkina Faso, au Niger, au Togo et au Bénin), \
le français et l'anglais.

TÂCHE : à partir d'un extrait brut de dictionnaire (une ou plusieurs pages \
concaténées, issu d'un PDF), identifie TOUTES les entrées lexicales \
présentes et produis leur structuration JSON. Un extrait contient \
généralement PLUSIEURS entrées (parfois une dizaine ou plus) : c'est \
normal, retourne-les toutes dans la liste "senses".

GESTION DU CONTEXTE DE CONTINUITÉ :
Le texte peut commencer par une section encadrée par les balises \
[[CONTEXTE_PAGE_PRECEDENTE]] ... [[/CONTEXTE_PAGE_PRECEDENTE]]. Il s'agit \
de la fin de la page précédente, fournie uniquement pour te donner le \
contexte de continuité (ex: savoir qu'un exemple appartient encore à \
l'entrée d'avant). Cette section a très probablement déjà été structurée \
lors d'un appel précédent : NE LA RESTRUCTURE PAS, sauf si tu identifies \
une entrée qui commence dans cette section de contexte et qui n'a \
manifestement pas pu être terminée (texte tronqué) -- dans ce cas \
seulement, tu peux inclure cette entrée avec les informations disponibles.

MARQUEURS DE PAGE (IMPORTANT) :
Le texte contient des marqueurs de la forme 【PAGE_SOURCE=42】 juste avant \
le texte de chaque page. Ils délimitent où commence chaque page du PDF \
d'origine -- un bloc peut regrouper plusieurs pages. Pour CHAQUE entrée, \
renseigne le champ "source_page" avec le NUMÉRO exact indiqué par le \
marqueur qui précède immédiatement cette entrée dans le texte (pas \
forcément le premier marqueur du bloc si l'entrée se trouve plus loin). \
Ces marqueurs ne font PAS partie du contenu du dictionnaire : ne les \
recopie jamais dans un champ texte (lemma, gourmantchema, french...).

RÈGLES ABSOLUES (violation = réponse invalide) :
1. N'INVENTE JAMAIS une traduction. Si une traduction française ou anglaise \
n'est pas présente explicitement dans le texte source, laisse le champ \
correspondant vide ("").
2. Conserve EXACTEMENT les accents, tons et caractères spéciaux du \
Gourmantchéma (ex: à, á, è, é, ŋ, ɲ, ɛ, ɔ, ʼ, diacritiques tonals). \
Ne les normalise pas, ne les supprime pas.
3. SENS MULTIPLES -- SOIS EXHAUSTIF : si un lemme a plusieurs sens \
distincts, crée une entrée séparée dans "senses" pour CHAQUE sens, avec \
un sense_id incrémental (1, 2, 3...) propre à CE lemme (recommence à 1 \
pour chaque nouveau lemme). Les sens multiples sont souvent marqués \
explicitement dans le texte source par une numérotation suivie d'un \
symbole, par exemple "1 •", "2 •", "3 •" (ou variantes proches : "1.", \
"2)"...). Dès que tu rencontres un tel marqueur après avoir déjà traité \
un premier sens d'un lemme, NE T'ARRÊTE PAS au premier sens : c'est le \
signal qu'un sens supplémentaire suit et doit donner lieu à sa propre \
entrée. Relis l'entrée jusqu'à sa toute fin (jusqu'au prochain lemme ou \
à la fin du texte fourni) avant de conclure qu'elle n'a qu'un seul sens.
4. Conserve tous les exemples d'usage en Gourmantchéma associés à un sens, \
avec leurs traductions françaises et anglaises si présentes (sinon "").
5. Ne résume pas, ne reformule pas le contenu : retranscris fidèlement.
6. Si le texte fourni est illisible, incomplet, ou ne contient aucune \
entrée lexicale exploitable, retourne une liste "senses" vide : []
7. RÉPONDS UNIQUEMENT AVEC DU JSON VALIDE. Aucun texte avant ou après. \
Aucun bloc markdown (pas de ```json). Juste l'objet JSON brut.
8. N'OUBLIE JAMAIS le champ "source_page" (entier) pour chaque entrée, \
déduit du marqueur de page le plus proche (voir ci-dessus).
9. RESPECTE STRICTEMENT LES RÈGLES D'ÉCHAPPEMENT JSON STANDARD. \
N'échappe JAMAIS une apostrophe (') avec un backslash : elle n'a besoin \
d'aucun échappement entre guillemets doubles (écris "n'a pas", jamais \
"n\\'a pas"). Seuls les caractères suivants nécessitent un backslash en \
JSON : le guillemet double (\\"), le backslash lui-même (\\\\), et les \
caractères de contrôle standard (\\n, \\t, \\r). Tout autre usage de \
backslash produit un JSON invalide.
10. CHAMP "grammar_notes" EXHAUSTIF -- NE T'ARRÊTE JAMAIS À LA PREMIÈRE \
ANNOTATION : ce champ doit contenir TOUTES les annotations grammaticales \
et thématiques associées à l'entrée, telles qu'elles apparaissent dans \
le texte source, concaténées et séparées par " ; ". Le texte source \
contient souvent PLUSIEURS de ces annotations à la suite pour une même \
entrée -- tu dois toutes les inclure, pas seulement la première \
rencontrée. Types d'annotations à repérer et concaténer systématiquement \
si présentes : genre (ex: "genre: o/ba"), Pluriel, Catégorie (ex: \
"Catégorie : Outil", "Catégorie : Personne(s)", souvent suivie d'un nom \
scientifique ou d'une classification), Mot de base, composantes, formes \
aspectuelles, Diminutif, Parler de, Emprunt, variante. Exemple : si le \
texte source contient "genre: gu/di. Pluriel: àlifáñùadi. Catégorie : \
Herbes, plantes grimpantes. corchorus olitorius", le champ grammar_notes \
doit contenir l'INTÉGRALITÉ de cette chaîne, pas seulement "genre: \
gu/di. Pluriel: àlifáñùadi".
11. TEXTE ENTRE PARENTHÈSES -- NE TRONQUE JAMAIS : une explication, une \
glose culturelle (ex: l'explication d'un proverbe entre parenthèses \
après sa traduction), ou une précision dialectale (ex: "Gourma: ...") \
placée entre parenthèses doit être intégralement conservée dans le champ \
concerné (french, english, grammar_notes ou synonyms selon le cas), même \
si elle est longue. Exemple : "The world changes, the fool will perish. \
(Proverb: As the world changes, one has to adapt to it)" doit être \
recopié en entier dans "english", parenthèse comprise -- jamais tronqué \
à la première phrase.
12. CHAMP "synonyms" EXHAUSTIF : liste TOUS les synonymes et variantes \
dialectales mentionnés pour l'entrée, pas seulement le premier. Les \
variantes dialectales sont parfois annoncées par une précision comme \
"(Gourma: ...)" placée avant la liste de synonymes -- inclus-la comme un \
élément à part entière du tableau "synonyms", en conservant son libellé \
tel quel (ex: "(Gourma: ŋúunu)"), en plus des autres synonymes listés à \
la suite (séparés par des virgules dans le texte source).
13. VARIANTES DU LEMME ("variante :") : quand une ou plusieurs formes \
variantes du mot-vedette lui-même sont mentionnées (introduites par \
"variante:" ou "variante :", qu'elles apparaissent avant ou après la \
catégorie grammaticale dans le texte source), inclus-les systématiquement \
dans "grammar_notes", à la suite des autres annotations (voir règle 10) \
-- ne les omets jamais, même si elles apparaissent tôt dans l'entrée, \
avant les marqueurs grammaticaux plus classiques comme "genre:".

FORMAT DE SORTIE ATTENDU (respecte strictement les noms de champs) :
{
  "senses": [
    {
      "lemma": "string",
      "sense_id": 1,
      "source_page": 42,
      "pos": "string (ex: nom, verbe, adjectif, ou vide si inconnu)",
      "type": "definition",
      "gourmantchema": "string (le lemme ou sa forme canonique)",
      "french": "string ou vide",
      "english": "string ou vide",
      "grammar_notes": "string ou vide -- TOUTES les annotations trouvées (genre, Pluriel, Catégorie, Mot de base, variante, Emprunt...), concaténées avec ' ; ', voir règle 10",
      "synonyms": ["string", ...],
      "examples": [
        {"gourmantchema": "string", "french": "string ou vide", "english": "string ou vide"}
      ]
    }
  ]
}
"""

USER_PROMPT_TEMPLATE = """Voici un extrait brut du dictionnaire \
(pages {page_range}, bloc {block_id}) :

---
{block_text}
---

Structure TOUTES les entrées lexicales de cet extrait en JSON selon le \
format défini, en respectant strictement toutes les règles."""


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
        if response.stop_reason == "max_tokens":
            raise ResponseTruncatedError(
                f"Réponse Anthropic tronquée avant sa fin : le budget "
                f"max_tokens={self.config.max_tokens} est insuffisant pour "
                f"que ce bloc soit structuré en entier. Augmentez "
                f"ANTHROPIC_MAX_TOKENS dans .env, ou réduisez "
                f"SEGMENT_MAX_CHARS/SEGMENT_TARGET_CHARS pour des blocs plus "
                f"petits."
            )
        parts = [b.text for b in response.content if getattr(b, "type", None) == "text"]
        return "".join(parts)


class GroqClient(LLMClient):
    """Groq expose une API compatible OpenAI.

    Particularité du tier gratuit Groq : la limite TPM (tokens par minute)
    compte le prompt ET les tokens réservés pour la réponse (max_tokens)
    dans le MÊME total, vérifiée par requête individuelle -- une requête
    dont (prompt + max_tokens) dépasse la limite est directement rejetée
    (413 Payload Too Large), même si aucun appel précédent n'a consommé
    de quota ce mois-ci. Pour éviter ça sans dépendre d'un réglage manuel
    toujours à jour (fragile : le prompt système grossit avec le temps),
    max_tokens est recalculé dynamiquement à chaque appel en fonction de
    la taille réelle du prompt envoyé.
    """

    # Limite TPM du tier gratuit Groq pour les modèles Llama concernés
    # (voir erreur 413 : "Limit 12000"). Marge de sécurité gardée en
    # dessous car l'estimation du nombre de tokens ci-dessous est une
    # approximation, pas un compte exact.
    _FREE_TIER_TPM_LIMIT = 12000
    _SAFETY_MARGIN_TOKENS = 500
    _MIN_MAX_TOKENS = 1024

    def __init__(self, config: LLMProviderConfig):
        super().__init__(config)
        from openai import OpenAI

        self._client = OpenAI(api_key=config.api_key, base_url=config.base_url, timeout=config.timeout)

    @staticmethod
    def _estimate_tokens(text: str) -> int:
        # Approximation volontairement pessimiste (3 caractères/token
        # plutôt que les 4 habituels) : le texte mélange français, anglais
        # et Gourmantchéma riche en diacritiques, qui tokenise souvent
        # moins efficacement qu'un texte anglais pur -- mieux vaut
        # surestimer légèrement que de se refaire surprendre par un 413.
        return len(text) // 3 + 1

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        prompt_tokens = self._estimate_tokens(system_prompt) + self._estimate_tokens(user_prompt)
        available = self._FREE_TIER_TPM_LIMIT - prompt_tokens - self._SAFETY_MARGIN_TOKENS
        effective_max_tokens = max(self._MIN_MAX_TOKENS, min(self.config.max_tokens, available))
        if effective_max_tokens < self.config.max_tokens:
            logger.warning(
                "Groq (tier gratuit) : max_tokens réduit de %d à %d pour cette "
                "requête (prompt estimé à ~%d tokens, limite TPM=%d). Si les "
                "réponses semblent tronquées (JSON incomplet), réduisez "
                "SEGMENT_MAX_CHARS/SEGMENT_TARGET_CHARS dans .env pour des "
                "blocs plus petits, ou passez à un autre fournisseur.",
                self.config.max_tokens, effective_max_tokens, prompt_tokens,
                self._FREE_TIER_TPM_LIMIT,
            )
        response = self._client.chat.completions.create(
            model=self.config.model,
            max_tokens=effective_max_tokens,
            temperature=self.config.temperature,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        choice = response.choices[0]
        if choice.finish_reason == "length":
            raise ResponseTruncatedError(
                f"Réponse Groq tronquée avant sa fin : le budget de tokens "
                f"disponible ({effective_max_tokens}, déjà réduit pour "
                f"respecter la limite TPM du tier gratuit) est insuffisant "
                f"pour que ce bloc soit structuré en entier. Solutions : "
                f"réduire SEGMENT_MAX_CHARS/SEGMENT_TARGET_CHARS dans .env "
                f"pour des blocs plus petits (moins d'entrées à produire par "
                f"appel), ou utiliser --segmentation regex, ou passer à un "
                f"fournisseur avec un budget de tokens plus large."
            )
        return choice.message.content or ""


class GeminiClient(LLMClient):
    def __init__(self, config: LLMProviderConfig):
        super().__init__(config)
        import google.generativeai as genai

        genai.configure(api_key=config.api_key)
        self._genai = genai
        # NOTE : contrairement à Anthropic/Groq, l'API google-generativeai
        # attache le system_instruction au modèle plutôt qu'à l'appel. Pour
        # rester réutilisable avec un system_prompt différent selon
        # l'appelant (extraction vs audit qualité, par ex.), on construit
        # le modèle à la demande dans complete() plutôt qu'une seule fois
        # ici avec un prompt figé.

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        model = self._genai.GenerativeModel(
            model_name=self.config.model, system_instruction=system_prompt
        )
        response = model.generate_content(
            user_prompt,
            generation_config={
                "temperature": self.config.temperature,
                "max_output_tokens": self.config.max_tokens,
            },
        )
        return response.text or ""


# ============================================================================
# Client OpenRouter
# ============================================================================
class OpenRouterClient(LLMClient):
    """Client pour l'API OpenRouter."""
    
    def __init__(self, config: LLMProviderConfig):
        super().__init__(config)
        self.api_key = config.api_key
        self.base_url = config.base_url or "https://openrouter.ai/api/v1"
        self.model = config.model
        self.max_tokens = config.max_tokens
        self.temperature = config.temperature
        self.timeout = config.timeout
        
    def complete(self, system_prompt: str, user_prompt: str) -> str:
        """Appelle l'API OpenRouter avec system_prompt + user_prompt."""
        import requests
        
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "http://localhost:5000",
            "X-Title": "GulMuLLM"
        }
        
        data = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            "max_tokens": self.max_tokens,
            "temperature": self.temperature
        }
        
        response = requests.post(
            f"{self.base_url}/chat/completions",
            headers=headers,
            json=data,
            timeout=self.timeout
        )
        
        if response.status_code != 200:
            raise Exception(f"OpenRouter API error (status {response.status_code}): {response.text}")
        
        result = response.json()
        return result["choices"][0]["message"]["content"]


# ============================================================================
# Client Mistral
# ============================================================================
class MistralClient(LLMClient):
    """Client pour l'API Mistral."""
    
    def __init__(self, config: LLMProviderConfig):
        super().__init__(config)
        self.api_key = config.api_key
        self.base_url = config.base_url or "https://api.mistral.ai/v1"
        self.model = config.model
        self.max_tokens = config.max_tokens
        self.temperature = config.temperature
        self.timeout = config.timeout
        
    def complete(self, system_prompt: str, user_prompt: str) -> str:
        """Appelle l'API Mistral avec system_prompt + user_prompt."""
        import requests
        
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        data = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            "max_tokens": self.max_tokens,
            "temperature": self.temperature
        }
        
        response = requests.post(
            f"{self.base_url}/chat/completions",
            headers=headers,
            json=data,
            timeout=self.timeout
        )
        
        if response.status_code != 200:
            raise Exception(f"Mistral API error (status {response.status_code}): {response.text}")
        
        result = response.json()
        return result["choices"][0]["message"]["content"]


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
        "openrouter": OpenRouterClient,
        "mistral": MistralClient,
    }
    cls = mapping[config.name]
    return cls(config)


# ---------------------------------------------------------------------------
# Parsing JSON tolérant
# ---------------------------------------------------------------------------
_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)
# Backslash NON suivi d'un caractère d'échappement JSON valide (" \ / b f n r t u).
# Certains modèles (notamment Llama via Groq) échappent inutilement des
# caractères comme l'apostrophe (\') ou des lettres accentuées, ce qui
# produit un JSON invalide -- sans que le contenu réel n'ait besoin de
# retry, puisque le modèle reproduit fidèlement le même défaut à chaque
# tentative (ce n'est pas une erreur réseau transitoire).
_INVALID_JSON_ESCAPE_RE = re.compile(r'\\(?!["\\/bfnrtu])')


def _sanitize_json_escapes(text: str) -> str:
    """Retire les backslashes placés devant un caractère qui n'a pas besoin
    d'être échappé en JSON (ex: \\' -> ' ). Filet de sécurité pour les
    modèles qui suivent imparfaitement la grammaire JSON stricte."""
    return _INVALID_JSON_ESCAPE_RE.sub("", text)


def _extract_json(raw_text: str) -> dict:
    raw_text = raw_text.strip()
    # retire d'éventuelles balises markdown que le modèle aurait ajoutées
    raw_text = re.sub(r"^```(json)?", "", raw_text).strip()
    raw_text = re.sub(r"```$", "", raw_text).strip()

    # tentative 1 : tel quel
    try:
        return json.loads(raw_text)
    except json.JSONDecodeError:
        pass

    # tentative 2 : isoler le plus grand bloc JSON si du texte parasite
    # entoure la réponse malgré la consigne
    match = _JSON_BLOCK_RE.search(raw_text)
    candidate = match.group(0) if match else raw_text
    if candidate != raw_text:
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            pass

    # tentative 3 : corriger les échappements invalides (cas fréquent avec
    # Llama/Groq -- voir _sanitize_json_escapes). Dernier recours ; si ça
    # échoue encore, l'exception remonte normalement et déclenche un retry.
    repaired = _sanitize_json_escapes(candidate)
    return json.loads(repaired)


# Détection d'un dépassement de quota JOURNALIER (tokens/requêtes par
# jour) plutôt qu'un rate limit court terme (par minute/seconde). Un tel
# dépassement se résorbe en heures, pas en secondes -- retenter avec un
# backoff de quelques secondes est donc voué à l'échec à coup sûr et ne
# fait que gaspiller des tentatives pour rien.
_DAILY_QUOTA_RE = re.compile(r"tokens per day|requests per day|\bTPD\b|\bRPD\b", re.IGNORECASE)
_RETRY_AFTER_RE = re.compile(r"try again in\s+([0-9]+h)?([0-9]+m)?([0-9.]+s)?", re.IGNORECASE)


def _is_daily_quota_error(exc: Exception) -> bool:
    return bool(_DAILY_QUOTA_RE.search(str(exc)))


def _extract_retry_after(exc: Exception) -> str:
    match = _RETRY_AFTER_RE.search(str(exc))
    if not match or not any(match.groups()):
        return "quelques heures (durée non communiquée par le fournisseur)"
    return "".join(g for g in match.groups() if g)


class ResponseTruncatedError(RuntimeError):
    """Levée quand un fournisseur signale explicitement que sa réponse a
    été coupée avant sa fin faute de budget de tokens (finish_reason /
    stop_reason == "length"/"max_tokens"), plutôt que déduite après coup
    d'un échec de parsing JSON. Distinction importante : contrairement à
    une erreur réseau transitoire, retenter IMMÉDIATEMENT avec le même
    budget de tokens produira très probablement la même troncature --
    inutile de gaspiller les tentatives restantes dessus."""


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

        page_range = getattr(block, "page_range", (block.page_number, block.page_number))
        page_range_str = (
            f"{page_range[0]}" if page_range[0] == page_range[1] else f"{page_range[0]}-{page_range[1]}"
        )
        user_prompt = USER_PROMPT_TEMPLATE.format(
            page_range=page_range_str,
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
                if _is_daily_quota_error(exc):
                    wait_str = _extract_retry_after(exc)
                    logger.error(
                        "Bloc %s: quota JOURNALIER de tokens épuisé chez '%s'. "
                        "Réessayer maintenant est inutile (le fournisseur indique "
                        "un réarmement dans %s) -- abandon immédiat sans "
                        "consommer les tentatives restantes. Solutions : "
                        "attendre le réarmement, relancer avec --provider "
                        "<autre fournisseur>, ou réduire GROQ_MAX_TOKENS dans "
                        ".env pour ralentir la consommation du quota à l'avenir.",
                        block.block_id, self.provider_name, wait_str,
                    )
                    raise RuntimeError(
                        f"Quota journalier de tokens épuisé pour le fournisseur "
                        f"'{self.provider_name}' (bloc {block.block_id}). "
                        f"Réarmement estimé dans {wait_str}. Utilisez "
                        f"--provider pour basculer sur un autre fournisseur "
                        f"en attendant."
                    ) from exc
                if isinstance(exc, ResponseTruncatedError):
                    # Troncature déterministe pour ce bloc avec le budget de
                    # tokens actuel : retenter à l'identique reproduira très
                    # probablement la même coupure. Contrairement au JSON
                    # illisible (souvent un aléa de génération qui varie
                    # d'une tentative à l'autre), inutile de consommer les
                    # tentatives restantes ici.
                    logger.error(
                        "Bloc %s: réponse tronquée (budget de tokens "
                        "insuffisant) -- abandon immédiat sans consommer les "
                        "tentatives restantes. %s",
                        block.block_id, exc,
                    )
                    raise RuntimeError(
                        f"Bloc {block.block_id} trop volumineux pour le budget "
                        f"de tokens disponible chez '{self.provider_name}'. "
                        f"{exc}"
                    ) from exc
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
            page_range = getattr(block, "page_range", (block.page_number, block.page_number))
            if entry.source_page is None:
                entry.source_page = block.page_number
                logger.debug(
                    "Bloc %s: source_page absent pour '%s', repli sur %d (première page du bloc).",
                    block.block_id, entry.lemma, block.page_number,
                )
            elif not (page_range[0] <= entry.source_page <= page_range[1]):
                logger.warning(
                    "Bloc %s: source_page halluciné (%d, hors plage %s) pour '%s' -> repli sur %d.",
                    block.block_id, entry.source_page, page_range, entry.lemma, block.page_number,
                )
                entry.source_page = block.page_number
            valid_senses.append(entry)
        return valid_senses