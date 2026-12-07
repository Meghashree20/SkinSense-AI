"""Shared access and lookup helpers for the single skincare knowledge base."""

import json
import re
from functools import lru_cache
from pathlib import Path

KNOWLEDGE_PATH = Path(__file__).resolve().parents[1] / "data" / "skincare_knowledge.json"


@lru_cache(maxsize=1)
def load_knowledge_base() -> dict:
    try:
        knowledge = json.loads(KNOWLEDGE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("Skincare knowledge base could not be loaded") from exc
    if not isinstance(knowledge, dict) or not isinstance(
        knowledge.get("ingredients"), list
    ):
        raise RuntimeError("Skincare knowledge base has an invalid structure")
    return knowledge


def normalize_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", value.casefold())


def ingredient_aliases(ingredient: dict) -> set[str]:
    return {
        normalize_name(value)
        for value in [
            ingredient["id"],
            ingredient["name"],
            *ingredient.get("aliases", []),
        ]
    }


def resolve_ingredient(value: str, knowledge: dict) -> dict | None:
    normalized = normalize_name(value)
    if not normalized:
        return None
    for ingredient in knowledge["ingredients"]:
        if normalized in ingredient_aliases(ingredient):
            return ingredient
    return None


def restricted_ingredient_ids(profile: dict, knowledge: dict) -> set[str]:
    restrictions = [
        str(value)
        for key in ("allergies", "ingredient_restrictions")
        for value in (
            profile.get(key)
            if isinstance(profile.get(key), list)
            else []
        )
        if str(value).strip()
    ]
    normalized_restrictions = [normalize_name(value) for value in restrictions]
    return {
        ingredient["id"]
        for ingredient in knowledge["ingredients"]
        if any(
            alias and alias in restriction
            for alias in ingredient_aliases(ingredient)
            for restriction in normalized_restrictions
        )
    }


def source_urls(ingredient: dict, knowledge: dict) -> list[str]:
    sources = {
        source["id"]: source["url"]
        for source in knowledge.get("sources", [])
    }
    return [
        sources[source_id]
        for source_id in ingredient.get("sources", [])
        if source_id in sources
    ]


