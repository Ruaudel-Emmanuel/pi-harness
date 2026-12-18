"""Routage automatique des modèles Mistral (18/12/2026).

Chaque ordre reçu en --ask est routé automatiquement vers un profil :
  - nano-low    : mistral-5-0-nano  @ low   (tâches courtes du quotidien)
  - flash-low   : mistral-5-0-flash @ low   (défaut)
  - flash-high  : mistral-5-0-flash @ high  (diagnostic/audit/recherche/code)
  - flash-max   : mistral-5-0-flash @ max   (demandes explicites uniquement)

Stratégie en 3 niveaux :
  1. classify_rules  : règles déterministes gratuites (mots-clés) ;
  2. classify_llm    : si rien ne matche, appel au routeur (HARNESS_ROUTER_MODEL,
                       mistral-5-0-nano par défaut) qui renvoie le profil en JSON ;
  3. fallback        : flash-low.

--model en CLI (explicit_model) reste prioritaire.
HARNESS_ROUTING=off désactive tout.
"""
import json
import re
from typing import Any

# --- Profils ---------------------------------------------------------------

ROUTING_PROFILES: dict[str, dict[str, str]] = {
    "nano-low": {"model": "mistral-5-0-nano", "effort": "low"},
    "flash-low": {"model": "mistral-5-0-flash", "effort": "low"},
    "flash-high": {"model": "mistral-5-0-flash", "effort": "high"},
    "flash-max": {"model": "mistral-5-0-flash", "effort": "max"},
}

DEFAULT_PROFILE = "flash-low"


# --- Helpers ---------------------------------------------------------------

def is_mistral_model_name(name: str) -> bool:
    """True si le nom de modèle est un modèle Mistral (y compris via OpenRouter)."""
    if not name:
        return False
    n = name.lower()
    return "mistral" in n


def _supports_reasoning_impl(model: str, prefixes: tuple[str, ...]) -> bool:
    m = model.lower()
    return any(m.startswith(p.lower()) or p.lower() in m for p in prefixes)


def supports_reasoning(model: str, cfg: Any) -> bool:
    """True si le modèle supporte reasoning_effort (selon cfg.reasoning_model_prefixes)."""
    prefixes = getattr(cfg, "reasoning_model_prefixes", ("mistral-5", "mistral-large"))
    return _supports_reasoning_impl(model, tuple(prefixes))


# --- Niveau 1 : règles déterministes ----------------------------------------

_RULES: list[tuple[str, list[re.Pattern[str]]]] = [
    ("flash-max", [
        re.compile(r"\b(effort|raisonnement)\s+(max|maximum)\b", re.I),
        re.compile(r"\bmax\b.{0,20}(effort|raisonnement)", re.I),
        re.compile(r"\bprofile?\s+max\b", re.I),
    ]),
    ("flash-high", [
        re.compile(r"\b(audit|audite|diagnostic|diagnostiquer|debug|déboguer|analyse|analyser)\b", re.I),
        re.compile(r"\b(pourquoi|ne répond plus|ne fonctionne plus|plant|bug|erreur)\b.{0,60}(log|journal|analyse)", re.I),
        re.compile(r"\b(recherche|rechercher|enquête|étude)\b", re.I),
        re.compile(r"\b(écrire|créer|développer|implémenter|refactoriser|optimiser)\b.{0,30}\b(script|code|programme|fonction|module)\b", re.I),
        re.compile(r"\b(script|code|programme)\b.{0,30}\b(écrire|créer|développer|écrire|corriger|modifier)\b", re.I),
        re.compile(r"\b(coder|programmer)\b", re.I),
        re.compile(r"\brefactor\b|\boptimis(er|ation)\b|\bdebug\b", re.I),
        re.compile(r"\b(sécurité|sécuriser|vulnérabilité|fail2ban|pare-feu)\b", re.I),
        re.compile(r"\b(architecture|conception|design)\b", re.I),
    ]),
    ("nano-low", [
        re.compile(r"^\s*(uptime|date|heure|whoami|ls|pwd|df|du|free|ps|top|ss|netstat)\b", re.I),
        re.compile(r"^\s*/log\b", re.I),
        re.compile(r"^\s*/(help|aide|exit|quit)\b", re.I),
        re.compile(r"\b(liste|affiche|montre|donne)\s+(les |le |la )?(ports|processus|disque|mémoire|conteneur|services)\b", re.I),
        re.compile(r"\b(quel|quelle|combien|est-ce que|statut|état)\b", re.I),
        re.compile(r"^.{0,80}[?.]\s*$", re.I),
    ]),
]


def classify_rules(prompt: str) -> str | None:
    """Niveau 1 : règles déterministes gratuites. Retourne un profil ou None."""
    for profile, patterns in _RULES:
        for pat in patterns:
            if pat.search(prompt):
                return profile
    return None


# --- Niveau 2 : routeur LLM ------------------------------------------------

ROUTER_SYSTEM = (
    "Tu es un routeur de modèles. Demande utilisateur -> UN profil parmi : "
    "nano-low, flash-low, flash-high, flash-max.\n"
    "- nano-low : question courte, commande simple (uptime, ls, statut…).\n"
    "- flash-low : tâche standard, réponse directe.\n"
    "- flash-high : diagnostic, audit, recherche, code, sécurité, analyse de logs.\n"
    "- flash-max : UNIQUEMENT si explicitement demandé (effort max / raisonnement maximum).\n"
    'Réponds UNIQUEMENT en JSON : {"profil": "<nom>"}'
)


def _extract_json(text: str) -> dict[str, Any] | None:
    """Extrait le premier objet JSON trouvé dans un texte."""
    if not text:
        return None
    # JSON direct
    try:
        return json.loads(text)
    except (json.JSONDecodeError, ValueError):
        pass
    # JSON noyé dans du texte
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0))
        except (json.JSONDecodeError, ValueError):
            return None
    return None


def classify_llm(cfg: Any, prompt: str) -> str:
    """Niveau 2 : appel au petit routeur (cfg.router_model), renvoie un profil.

    Lève RuntimeError si l'appel échoue (le fallback sera flash-low).
    """
    from .model import http_post_json  # import local pour éviter les cycles

    router_model = getattr(cfg, "router_model", "mistral-5-0-nano")
    payload = {
        "model": router_model,
        "messages": [
            {"role": "system", "content": ROUTER_SYSTEM},
            {"role": "user", "content": prompt[:2000]},
        ],
        "temperature": 0.0,
    }
    data = http_post_json(
        cfg.api_url,
        payload,
        headers={"Authorization": f"Bearer {cfg.api_key}"},
        timeout=min(getattr(cfg, "request_timeout", 120), 30),
    )
    content = data["choices"][0]["message"].get("content", "")
    parsed = _extract_json(content)
    if parsed:
        profil = parsed.get("profil") or parsed.get("profile")
        if profil in ROUTING_PROFILES:
            return profil
    raise RuntimeError(f"Routeur LLM : profil illisible dans {content!r}")


# --- API principale ---------------------------------------------------------

def route_task(
    cfg: Any, prompt: str, explicit_model: str | None = None
) -> tuple[str, str, str, str]:
    """Route une tâche vers (model, effort, profile, source).

    - explicit_model (--model CLI) est prioritaire absolu.
    - source ∈ {"--model", "regles", "llm", "fallback", "routing=off"}
    """
    # --model en CLI = prioritaire
    if explicit_model:
        effort = getattr(cfg, "reasoning_effort", "") or "low"
        return (explicit_model, effort, "manuel", "--model")

    mode = getattr(cfg, "routing", "auto")
    if mode == "off":
        return (getattr(cfg, "model", "mistral-5-0-flash"), "", "defaut", "routing=off")

    # Niveau 1 : règles déterministes
    profile = classify_rules(prompt)
    if profile:
        p = ROUTING_PROFILES[profile]
        return (p["model"], p["effort"], profile, "regles")

    # Niveau 2 : routeur LLM
    try:
        profile = classify_llm(cfg, prompt)
        p = ROUTING_PROFILES[profile]
        return (p["model"], p["effort"], profile, "llm")
    except Exception:  # noqa: BLE001 — fallback toujours sûr
        p = ROUTING_PROFILES[DEFAULT_PROFILE]
        return (p["model"], p["effort"], DEFAULT_PROFILE, "fallback")


def routing_line(result: tuple[str, str, str, str]) -> str:
    """Ligne 🧭 affichée dans le rapport Telegram pour chaque ordre."""
    model, effort, profile, source = result
    return (
        f"🧭 routage auto ({source}) : profil {profile} "
        f"-> modèle {model} @ effort {effort or 'defaut'}"
    )
