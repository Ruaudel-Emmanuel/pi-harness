"""Headroom (optionnel) : compression locale du contexte avant chaque appel API.

Principe : pi-harness reste 100 % stdlib. Si HARNESS_HEADROOM=1 et que le venv
headroom existe (HARNESS_HEADROOM_VENV), les messages sont compressés EN
LOCAL par `headroom-ai` avant chaque chat() — aucun appel réseau, aucune clé
API, aucun envoi de contenu (la compression est statistique/AST, in-process).
Les originaux restent dans le store CCR local (HARNESS_HEADROOM_CCR_DIR, défaut
~/.pi-harness/ccr) et l'outil `headroom_retrieve` permet au modèle d'en
réclamer un.

Si headroom est indisponible (venv absent, import KO) : fallback total,
aucun changement de comportement, le harness ne crash jamais.

Le store CCR est purgé automatiquement (TTL 7 jours, plafond 500 Mo) pour ne
pas alourdir le disque ni le backup home.
"""
import glob
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

from .config import Config

CCR_REF_RE = re.compile(r"^ccr://[A-Za-z0-9_\-]{1,64}$")
CCR_TTL_SECONDS = 7 * 24 * 3600      # 7 jours
CCR_MAX_BYTES = 500 * 1024 * 1024    # plafond 500 Mo
CCR_TARGET_BYTES = 300 * 1024 * 1024  # après purge, redescendre sous 300 Mo


def _venv_site_packages(venv: str) -> str | None:
    hits = sorted(glob.glob(os.path.join(venv, "lib", "python3.*", "site-packages")))
    return hits[-1] if hits else None


def _import_headroom(cfg: Config):
    """Importe le package headroom depuis le venv dédié. Retourne None si absent."""
    sp = _venv_site_packages(cfg.headroom_venv)
    if sp and sp not in sys.path:
        sys.path.insert(0, sp)
    try:
        import headroom  # type: ignore
        return headroom
    except Exception:
        return None


def headroom_enabled(cfg: Config) -> bool:
    return bool(getattr(cfg, "headroom", False)) and _import_headroom(cfg) is not None


def _purge_ccr(cfg: Config) -> None:
    """Purge opportuniste du store CCR : fichiers > TTL, puis plafond de taille.

    Appelée après chaque compression (coût ~ nul si rien à faire)."""
    d = Path(getattr(cfg, "headroom_ccr_dir", ""))
    try:
        if not d.is_dir():
            return
        now = time.time()
        files = sorted(d.rglob("*"), key=lambda p: p.stat().st_mtime if p.is_file() else 0)
        total = 0
        for p in files:
            if not p.is_file():
                continue
            total += p.stat().st_size
            if now - p.stat().st_mtime > CCR_TTL_SECONDS:
                try:
                    p.unlink()
                    total -= p.stat().st_size if p.exists() else 0
                except OSError:
                    pass
        if total > CCR_MAX_BYTES:
            for p in files:  # les plus vieux d'abord
                if not p.is_file() or total <= CCR_TARGET_BYTES:
                    break
                try:
                    size = p.stat().st_size
                    p.unlink()
                    total -= size
                except OSError:
                    pass
    except Exception:
        pass  # la purge ne doit jamais casser une compression


def headroom_compress(cfg: Config, messages: list[dict[str, Any]], model_name: str):
    """Compresse les blocs récents du contexte. Retourne (messages, stats|None).

    Early-return si le contexte total < HARNESS_HEADROOM_MIN_CHARS : en dessous,
    la compression ne gagne pratiquement rien et on économise l'appel.
    """
    if not getattr(cfg, "headroom", False):
        return messages, None
    total = sum(len(str(m.get("content") or "")) for m in messages)
    if total < int(getattr(cfg, "headroom_min_chars", 8000)):
        return messages, None
    hr = _import_headroom(cfg)
    if hr is None:
        return messages, None
    # Store CCR local : variable d'env lue par headroom + TTL par défaut 7 j.
    try:
        os.environ.setdefault("HEADROOM_CCR_SQLITE_PATH", str(Path(cfg.headroom_ccr_dir) / "ccr_store.db"))
        os.environ.setdefault("HEADROOM_CCR_TTL_SECONDS", str(CCR_TTL_SECONDS))
    except Exception:
        pass
    try:
        try:
            result = hr.compress(messages, model=model_name, store_dir=str(cfg.headroom_ccr_dir))
        except TypeError:
            result = hr.compress(messages, model=model_name)
        stats = {
            "model": model_name,
            "tokens_before": getattr(result, "tokens_before", getattr(result, "tokensBefore", None)),
            "tokens_after": getattr(result, "tokens_after", getattr(result, "tokensAfter", None)),
            "tokens_saved": getattr(result, "tokens_saved", getattr(result, "tokensSaved", None)),
        }
        _purge_ccr(cfg)
        return list(result.messages), stats
    except Exception:
        # headroom ne doit JAMAIS casser un tour : fallback = messages tels quels
        return messages, None


def headroom_retrieve(cfg: Config, ref: str) -> str:
    """Récupère l'original d'un bloc compressé depuis le store CCR local.

    Sécurité : la référence doit être un marqueur ccr:// court (pas de chemin)."""
    if not CCR_REF_RE.match(ref or ""):
        return f"Référence invalide : {ref!r} (attendu un marqueur ccr:// court, ex. ccr://a1b2c3)"
    hr = _import_headroom(cfg)
    if hr is None:
        return "headroom indisponible (venv absent) : original non récupérable."
    try:
        os.environ.setdefault("HEADROOM_CCR_SQLITE_PATH", str(Path(cfg.headroom_ccr_dir) / "ccr_store.db"))
        retrieve = getattr(hr, "retrieve", None)
        if callable(retrieve):
            return str(retrieve(ref))
        for attr in ("store", "ccr", "ccr_store", "compression_store"):
            store = getattr(hr, attr, None)
            if store is not None and hasattr(store, "get"):
                return str(store.get(ref))
        return ("Échec : aucune API retrieve trouvée dans cette version de headroom "
                f"({getattr(hr, '__version__', '?')}). Voir docs.headroomlabs.ai/docs/ccr")
    except Exception as e:  # noqa: BLE001
        return f"Erreur retrieve {ref}: {type(e).__name__}: {e}"
