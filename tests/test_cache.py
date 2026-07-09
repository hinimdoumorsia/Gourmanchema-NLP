from pathlib import Path

from src.cache import ExtractionCache


def test_cache_set_and_get(tmp_path: Path):
    cache = ExtractionCache(cache_dir=tmp_path, enabled=True)
    key = cache.make_key("anthropic", "model-x", "v1", "texte du bloc")
    assert cache.get(key) is None
    cache.set(key, {"senses": []})
    assert cache.get(key) == {"senses": []}


def test_cache_disabled_never_returns(tmp_path: Path):
    cache = ExtractionCache(cache_dir=tmp_path, enabled=False)
    key = cache.make_key("anthropic", "model-x", "v1", "texte")
    cache.set(key, {"senses": []})
    assert cache.get(key) is None


def test_cache_key_is_deterministic(tmp_path: Path):
    cache = ExtractionCache(cache_dir=tmp_path)
    k1 = cache.make_key("groq", "m", "v1", "bloc identique")
    k2 = cache.make_key("groq", "m", "v1", "bloc identique")
    k3 = cache.make_key("groq", "m", "v1", "bloc different")
    assert k1 == k2
    assert k1 != k3
