"""Annuaire des équipes et résolution robuste des alias."""

import re
import unicodedata

ALIASES = {
    # Ligue 1
    "psg": "Paris Saint-Germain",
    "paris": "Paris Saint-Germain",
    "paris sg": "Paris Saint-Germain",
    "ol": "Olympique Lyonnais",
    "olympique lyonnais": "Olympique Lyonnais",
    "lyon": "Olympique Lyonnais",
    "om": "Olympique de Marseille",
    "marseille": "Olympique de Marseille",
    "as monaco": "AS Monaco",
    "monaco": "AS Monaco",
    "monaco fc": "AS Monaco",
    "losc": "LOSC Lille",
    "lille": "LOSC Lille",
    "leicester": "LOSC Lille",
    "ogn": "OGC Nice",
    "nice": "OGC Nice",
    "srfc": "Stade Rennais",
    "rennais": "Stade Rennais",
    "rcl": "RC Lens",
    "rc lens": "RC Lens",
    "brest": "Stade Brestois 29",
    "stade brestois": "Stade Brestois 29",
    # Liga
    "rma": "Real Madrid",
    "real madrid": "Real Madrid",
    "barca": "FC Barcelona",
    "barcelona": "FC Barcelona",
    "fc barcelona": "FC Barcelona",
    "atletico": "Atlético de Madrid",
    "atletico madrid": "Atlético de Madrid",
    "atlético madrid": "Atlético de Madrid",
    "sevilla": "Sevilla FC",
    "valencia": "Valencia CF",
    "real sociedad": "Real Sociedad",
    # Bundesliga
    "bayern": "Bayern München",
    "bayern munich": "Bayern München",
    "dortmund": "Borussia Dortmund",
    "borussia dortmund": "Borussia Dortmund",
    "leipzig": "RB Leipzig",
    "rb leipzig": "RB Leipzig",
    "leverkusen": "Bayer 04 Leverkusen",
    # Divers
    "inter": "Inter Milan",
    "inter mailand": "Inter Milan",
    "ac milan": "Inter Milan",
    "napoli": "SSC Napoli",
    "juventus": "Juventus Turin",
    "ajax": "AFC Ajax",
    "psv": "PSV Eindhoven",
}

_FALLBACKS = {
    "psg": "Paris Saint-Germain",
    "om": "Olympique de Marseille",
}


def normalize_name(name: str) -> str:
    """Normalise le nom d'une équipe (minuscules, alias)."""
    key = str(name).strip().lower()
    if key in ALIASES:
        return ALIASES[key]
    return str(name).strip()


def _comparison_key(name: str) -> str:
    """Clé insensible aux accents, espaces, tirets et ponctuation."""
    ascii_name = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]", "", ascii_name.lower())


def resolve_team(name: str, available_teams: list) -> str:
    """Résout un nom de fournisseur API vers une équipe du modèle.

    Les variantes telles que ``PSG``, ``Paris Saint-Germain`` et
    ``Paris Saint Germain`` sont traitées comme la même équipe.
    """
    raw_name = str(name).strip()
    normalized = normalize_name(name)
    candidates = (raw_name, normalized)
    for candidate in candidates:
        if candidate in available_teams:
            return candidate

    candidate_keys = {_comparison_key(candidate) for candidate in candidates}
    for team in available_teams:
        if _comparison_key(team) in candidate_keys:
            return team

    # L'éclaireur a découvert des noms et alias depuis les sources publiques :
    # un club jamais vu peut ainsi être reconnu sans modifier ce fichier.
    try:
        from .data_scout import resolve as scout_resolve

        resolved = scout_resolve(raw_name, available_teams)
        if resolved:
            return resolved
    except Exception:  # noqa: BLE001 - annuaire absent ou illisible
        pass
    return raw_name
