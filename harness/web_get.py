"""Outil read-only `web_get` pour pi-harness.

GET https uniquement sur une whitelist de domaines orientés UI/design
(uiverse.io, ui.shadcn.com, ui.aceternity.com, ui-skills.com,
fluidfunctionalism.com, github.com, raw.githubusercontent.com...).
Content-type texte uniquement, timeout 15 s, troncature 4000 caractères.
Aucun secret n'est jamais passé en paramètre ni loggé.
Surchargeable via HARNESS_WEB_GET_ALLOWED_HOSTS (liste séparée par des virgules).
"""
import os
import urllib.error
import urllib.request
from urllib.parse import urlparse

DEFAULT_HOSTS = (
    "uiverse.io,ui.shadcn.com,shadcn.io,ui.aceternity.com,ui-skills.com,"
    "fluidfunctionalism.com,github.com,raw.githubusercontent.com"
)
ALLOWED_HOSTS = {
    h.strip().lower()
    for h in os.environ.get("HARNESS_WEB_GET_ALLOWED_HOSTS", DEFAULT_HOSTS).split(",")
    if h.strip()
}
MAX_BYTES = 60000
TRUNCATE = 4000
TIMEOUT = 15


def _host_allowed(url):
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return False
    if host in ALLOWED_HOSTS:
        return True
    return any(host.endswith("." + h) for h in ALLOWED_HOSTS)


def run(url, truncate=TRUNCATE):
    """url: https://... sur un domaine whitelisté. Retourne le corps texte tronqué."""
    if not isinstance(url, str) or not url.startswith("https://"):
        return "REFUS : URL https obligatoire, reçu : %r" % (url[:80] if isinstance(url, str) else url)
    if not _host_allowed(url):
        return (
            "REFUS : domaine non whitelisté pour %s. Autorisés : %s. "
            "Modifier HARNESS_WEB_GET_ALLOWED_HOSTS dans ~/.pi-harness.env si besoin."
            % (urlparse(url).hostname, ", ".join(sorted(ALLOWED_HOSTS)))
        )
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "pi-harness-web-get/1.0",
            "Accept": "text/html,application/json,text/plain,text/css,text/markdown,*/*",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            ctype = (r.headers.get("Content-Type") or "").lower()
            if not any(t in ctype for t in ("text/", "application/json", "application/xml", "image/svg")):
                return "REFUS : content-type non texte (%s) pour %s" % (ctype, url)
            body = r.read(MAX_BYTES + 1).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return "HTTP %d pour %s : %s" % (e.code, url, e.reason)
    except Exception as e:
        return "ERREUR réseau pour %s : %s" % (url, e)
    if len(body) > MAX_BYTES:
        body = body[:MAX_BYTES] + "\n...[corps tronqué à %d o lus]" % MAX_BYTES
    if len(body) > truncate:
        body = body[:truncate] + "\n...[tronqué à %d caractères]" % truncate
    return body
