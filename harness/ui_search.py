"""Outil read-only `ui_search` pour pi-harness.

Recherche plein texte dans le catalogue de la bibliothèque UI locale
(/home/ubuntu/ui-lab/index.json, surchargeable via HARNESS_UI_LAB_DIR).
Retourne les entrées triées par pertinence avec leurs chemins de fichiers.
Aucune écriture, aucune exécution : lecture seule.
"""
import json
import os
import re

UI_LAB_DIR = os.environ.get("HARNESS_UI_LAB_DIR", "/home/ubuntu/ui-lab")
DEFAULT_LIMIT = 10


def _tokens(query):
    return [
        t
        for t in re.split(r"[^a-z0-9àâäéèêëîïôöùûüç]+", (query or "").lower())
        if len(t) >= 2
    ]


def run(query, category=None, limit=DEFAULT_LIMIT):
    """query: texte libre (ex: 'bouton lecture musique sombre'). category/limit optionnels."""
    if not query or not query.strip():
        return "REFUS : query vide. Usage: ui_search(query='lecteur audio', category='audio', limit=10)"
    index_path = os.path.join(UI_LAB_DIR, "index.json")
    if not os.path.isfile(index_path):
        return (
            "ui-lab introuvable : %s absent (HARNESS_UI_LAB_DIR=%s). "
            "Déployer /home/ubuntu/ui-lab/ d'abord (voir README-DEPLOIEMENT)." % (index_path, UI_LAB_DIR)
        )
    try:
        with open(index_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        return "index.json illisible (%s) : %s" % (index_path, e)

    items = (
        data.get("components", [])
        + data.get("blocks", [])
        + data.get("themes", [])
    )
    if category:
        items = [i for i in items if str(i.get("category", "")).lower() == category.lower()]

    toks = _tokens(query)
    if not toks:
        return "REFUS : aucun mot-clé exploitable dans %r" % query
    # pertinence minimale : au moins la moitié des mots-clés doivent matcher
    # (évite les faux positifs à score 1 sur une requête de 3-4 mots)
    min_score = max(1, (len(toks) + 1) // 2)

    scored = []
    for it in items:
        hay = " ".join(
            str(it.get(k, "")) for k in ("id", "name", "description", "tags", "source")
        ).lower()
        score = sum(1 for t in toks if t in hay)
        if score >= min_score:
            scored.append((score, it))
    scored.sort(key=lambda x: -x[0])

    if not scored:
        return (
            "Aucun résultat pour %r dans ui-lab (%d entrées, category=%r). "
            "Pistes : affiner la requête, filtrer category, ou ajouter un composant "
            "depuis sources/ ou web_get (voir AGENTS-UI.md §2)." % (query, len(items), category)
        )

    lines = ["%d résultat(s) pour %r :" % (min(len(scored), limit), query)]
    for score, it in scored[:limit]:
        files = it.get("files", [])
        paths = [os.path.join(UI_LAB_DIR, it.get("kind_path", ""), f) if it.get("kind_path") else os.path.join(UI_LAB_DIR, f) for f in files]
        lines.append(
            "- [%s] %s — %s (score=%d, source=%s)\n  catégorie: %s | tags: %s\n  fichiers: %s\n  %s"
            % (
                it.get("id", "?"),
                it.get("name", "?"),
                it.get("kind", it.get("category", "?")),
                score,
                it.get("source", "?"),
                it.get("category", "?"),
                ", ".join(it.get("tags", [])) if isinstance(it.get("tags"), list) else it.get("tags", ""),
                ", ".join(paths) if paths else "(voir meta.json)",
                it.get("description", ""),
            )
        )
    return "\n".join(lines)
