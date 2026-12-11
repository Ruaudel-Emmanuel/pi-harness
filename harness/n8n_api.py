"""Outil n8n_api : GET read-only sur l'API REST locale de n8n (ajout 11/12/2026).

Stdlib pur (urllib), GET uniquement. La clé API est lue depuis la config
(HARNESS_N8N_API_KEY dans ~/.pi-harness.env) : JAMAIS passée en paramètre
d'outil, JAMAIS loggée, JAMAIS en clair dans une commande shell.

CDC : artifact CDC-pi-harness-outils-query-db-n8n-api-2026-12-11.md, §4.
"""
import re
import urllib.error
import urllib.request
from typing import Callable
from urllib.parse import urlparse

from .config import Config

MAX_OUTPUT = 4000  # aligné sur tools.MAX_OUTPUT
TIMEOUT_S = 15
_PATH_OK = re.compile(r"^/[A-Za-z0-9/_-]+$")
BLOCKED_PREFIXES = ("/credentials", "/users", "/settings", "/audit")


class RefusedPath(Exception):
    """Levée quand le path demandé est interdit."""


def validate_path(path: str) -> str:
    if not isinstance(path, str) or not path.startswith("/"):
        raise RefusedPath("le path doit commencer par /")
    if ".." in path:
        raise RefusedPath("'..' interdit dans le path")
    if not _PATH_OK.match(path):
        raise RefusedPath(f"caractères non autorisés dans le path : {path!r}")
    low = path.lower()
    for pref in BLOCKED_PREFIXES:
        if low == pref or low.startswith(pref + "/"):
            raise RefusedPath(f"endpoint bloqué : {pref}")
    return path


def check_local_url(url: str) -> None:
    """La base API doit pointer vers localhost (jamais l'extérieur)."""
    host = urlparse(url).hostname or ""
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError(
            f"HARNESS_N8N_API_URL doit pointer vers 127.0.0.1/localhost, pas {url!r}"
        )


def run_get(
    cfg: Config,
    path: str,
    limit: int | None = None,
    opener: Callable = urllib.request.urlopen,
) -> str:
    """GET sur l'API locale n8n. La clé part en header, jamais dans l'URL."""
    if not getattr(cfg, "n8n_api_key", ""):
        return (
            "ERREUR : HARNESS_N8N_API_KEY non configurée dans ~/.pi-harness.env "
            "(aucune requête envoyée)"
        )
    try:
        p = validate_path(path)
    except RefusedPath as e:
        return f"REFUS : {e}"
    url = cfg.n8n_api_url.rstrip("/") + p
    if limit is not None:
        url += f"?limit={max(1, min(int(limit), 1000))}"
    req = urllib.request.Request(
        url,
        method="GET",
        headers={"X-N8N-API-KEY": cfg.n8n_api_key, "Accept": "application/json"},
    )
    try:
        with opener(req, timeout=TIMEOUT_S) as resp:
            status = resp.status
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")[:500]
        if e.code in (401, 403):
            return f"ERREUR : clé API invalide ou droits insuffisants (HTTP {e.code}) : {detail}"
        return f"ERREUR HTTP {e.code} : {detail}"
    except Exception as e:  # timeout, connexion refusée, etc.
        return f"ERREUR réseau ({type(e).__name__}) : {e}"
    if len(body) > MAX_OUTPUT:
        body = body[:MAX_OUTPUT] + (
            f"\n[TRONQUÉ — {MAX_OUTPUT} car, appeler avec un limit plus petit]"
        )
    return f"HTTP {status}\n{body}"
