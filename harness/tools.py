"""Étape 4 : les outils et la boucle.

Côté API Mistral, un outil = un schéma JSON annoncé au modèle. Côté
harness, un outil = une fonction Python. Le modèle choisit, le harness
exécute — JAMAIS l'inverse : le modèle ne touche pas au VPS directement.

PATCH 11/12/2026 : enregistrement des outils query_db et n8n_api (read-only).
"""
import subprocess
from typing import Any, Callable

from . import n8n_api, query_db, ui_search as _ui_search_mod, web_get as _web_get_mod
from .config import Config
from .guardrails import Guardrails
from .hooks import Hooks

MAX_OUTPUT = 4000  # caractères renvoyés au modèle par outil (protection du contexte)


def _clip(text: str) -> str:
    if len(text) > MAX_OUTPUT:
        return text[:MAX_OUTPUT] + f"\n… (tronqué, {len(text)} chars au total)"
    return text


class ToolRegistry:
    def __init__(self, cfg: Config, guardrails: Guardrails, hooks: Hooks) -> None:
        self.cfg = cfg
        self.guardrails = guardrails
        self.hooks = hooks
        self._handlers: dict[str, Callable[[dict[str, Any]], str]] = {}
        self._schemas: list[dict[str, Any]] = []
        self._register_all()

    # --- déclaration -----------------------------------------------------
    def register(
        self, name: str, description: str, parameters: dict[str, Any],
        handler: Callable[[dict[str, Any]], str],
    ) -> None:
        self._handlers[name] = handler
        self._schemas.append(
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": description,
                    "parameters": parameters,
                },
            }
        )

    def schemas(self) -> list[dict[str, Any]]:
        return self._schemas

    # --- exécution sécurisée d'un appel modèle ---------------------------
    def execute(self, name: str, arguments: dict[str, Any]) -> str:
        """Point d'entrée unique : gardes-fous -> hooks -> exécution -> hooks.
        Toute erreur devient une chaîne : le modèle la voit et réagit,
        le harness ne crash jamais."""
        handler = self._handlers.get(name)
        if handler is None:
            return f"Erreur : outil inconnu `{name}`."

        blocked = self.hooks.run_pre_tool(name, arguments)
        if blocked:
            self.hooks.run_on_error(name, arguments, f"bloqué: {blocked}")
            return f"Action refusée par un hook : {blocked}"

        try:
            self.guardrails.check_budget()
            result = handler(arguments)
            self.hooks.run_post_tool(name, arguments, result)
            return _clip(result)
        except Exception as e:  # noqa: BLE001 — toute erreur alimente le modèle
            msg = f"Erreur ({type(e).__name__}): {e}"
            self.hooks.run_on_error(name, arguments, msg)
            return msg

    # --- les outils concrets ---------------------------------------------
    def _register_all(self) -> None:
        self.register(
            "execute_command",
            "Exécute une commande en lecture sur le VPS. Whitelist stricte, "
            "pas de shell, pas de pipe ni expansion de variables.",
            {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "Commande complète, ex: 'docker ps'",
                    }
                },
                "required": ["command"],
            },
            self._tool_execute_command,
        )
        self.register(
            "read_file",
            "Lit un fichier texte du VPS (taille limitée).",
            {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            self._tool_read_file,
        )
        self.register(
            "write_file",
            "Écrit ou remplace un fichier texte. Interdit sur les chemins "
            "sensibles et l'espace du harness.",
            {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
            self._tool_write_file,
        )
        self.register(
            "list_dir",
            "Liste le contenu d'un répertoire (nom, type, taille).",
            {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
            self._tool_list_dir,
        )
        self.register(
            "end_turn",
            "Termine le tour immédiatement. À appeler quand la mission est "
            "accomplie et que la réponse finale est écrite.",
            {"type": "object", "properties": {}, "required": []},
            self._tool_end_turn,
        )
        # --- PATCH 11/12/2026 : outils read-only d'accès à n8n ---
        self.register(
            "query_db",
            "Requête SQL STRICTEMENT READ-ONLY sur la base Postgres de n8n "
            "(via docker exec psql encapsulé, sans mot de passe). Un seul "
            "statement SELECT/WITH/EXPLAIN. Tables credentials_entity, user, "
            "auth_identity, session bloquées.",
            {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Requête SQL read-only, ex: "
                        "SELECT id, name, active FROM workflow_entity ORDER BY name",
                    }
                },
                "required": ["query"],
            },
            lambda args: query_db.run_query(self.cfg, args["query"]),
        )
        self.register(
            "n8n_api",
            "GET read-only sur l'API REST locale de n8n (127.0.0.1:5678/api/v1). "
            "Endpoints /credentials, /users, /settings, /audit bloqués. "
            "La clé API est lue depuis la config du harness, jamais passée ici.",
            {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Chemin API commençant par /, ex: /workflows, /executions",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Limite de résultats (défaut 100, max 1000)",
                    },
                },
                "required": ["path"],
            },
            lambda args: n8n_api.run_get(self.cfg, args["path"], args.get("limit")),
        )
        # --- Outils ui_search / web_get (agent gestionnaire UI, 14/12/2026) ---
        self.register(
            "ui_search",
            "Recherche plein texte dans la bibliothèque UI locale "
            "(/home/ubuntu/ui-lab/index.json). Retourne les composants/blocs/thèmes "
            "avec leurs fichiers. Read-only. Toujours commencer une tâche UI par ici.",
            {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "mots-clés, ex: 'lecteur audio sombre'"},
                    "category": {"type": "string", "description": "filtre optionnel (audio, form, nav, theme...)"},
                    "limit": {"type": "integer", "description": "max résultats (défaut 10)"},
                },
                "required": ["query"],
            },
            self._tool_ui_search,
        )
        self.register(
            "web_get",
            "GET https read-only sur une whitelist de domaines UI (uiverse.io, ui.shadcn.com, "
            "ui.aceternity.com, ui-skills.com, fluidfunctionalism.com, github.com, "
            "raw.githubusercontent.com). Texte uniquement, tronqué à 4000 car. "
            "Pour aller chercher de nouveaux exemples à intégrer dans ui-lab.",
            {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "https://... domaine whitelisté"},
                    "truncate": {"type": "integer", "description": "taille max retour (défaut 4000)"},
                },
                "required": ["url"],
            },
            self._tool_web_get,
        )
        # --- Headroom (optionnel, 21/12/2026) : outil de récupération CCR HEADROOM-PATCH-20261221 ---
        try:
            from .headroom import headroom_enabled, headroom_retrieve
            if headroom_enabled(self.cfg):
                self.register(
                    "headroom_retrieve",
                    "Récupère le contenu ORIGINAL d'un bloc compressé par headroom "
                    "(référence ccr://... affichée dans le bloc compressé). "
                    "Lecture seule du store CCR local.",
                    {
                        "type": "object",
                        "properties": {
                            "ref": {"type": "string", "description": "marqueur CCR, ex: ccr://a1b2c3"},
                        },
                        "required": ["ref"],
                    },
                    lambda args: headroom_retrieve(self.cfg, args["ref"]),
                )
        except Exception:
            pass  # headroom absent : le harness reste 100 % stdlib
        self._turn_done = False

    def _tool_ui_search(self, args: dict[str, Any]) -> str:
        return _ui_search_mod.run(
            query=args.get("query", ""),
            category=args.get("category"),
            limit=int(args.get("limit", 10)),
        )

    def _tool_web_get(self, args: dict[str, Any]) -> str:
        return _web_get_mod.run(url=args.get("url", ""), truncate=int(args.get("truncate", 4000)))

    def _tool_execute_command(self, args: dict[str, Any]) -> str:
        argv = Guardrails.parse_argv(args["command"])
        self.guardrails.check_command(argv)
        proc = subprocess.run(
            argv, capture_output=True, text=True, timeout=60, shell=False
        )
        out = proc.stdout.strip()
        err = proc.stderr.strip()
        parts = [f"exit={proc.returncode}"]
        if out:
            parts.append(f"stdout:\n{out}")
        if err:
            parts.append(f"stderr:\n{err}")
        return "\n".join(parts)

    def _tool_read_file(self, args: dict[str, Any]) -> str:
        p = self.guardrails.check_path(args["path"], for_write=False)
        if not p.is_file():
            return f"Fichier introuvable : {p}"
        return p.read_text(encoding="utf-8", errors="replace")

    def _tool_write_file(self, args: dict[str, Any]) -> str:
        p = self.guardrails.check_path(args["path"], for_write=True)
        existed = p.exists()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(args["content"], encoding="utf-8")
        return f"Fichier {'remplacé' if existed else 'créé'} : {p}"

    def _tool_list_dir(self, args: dict[str, Any]) -> str:
        p = self.guardrails.check_path(args["path"], for_write=False)
        if not p.is_dir():
            return f"Répertoire introuvable : {p}"
        lines = []
        for child in sorted(p.iterdir())[:200]:
            kind = "d " if child.is_dir() else "f "
            size = 0 if child.is_dir() else child.stat().st_size
            lines.append(f"{kind}{size:>10}  {child.name}")
        return "\n".join(lines) or "(vide)"

    def _tool_end_turn(self, args: dict[str, Any]) -> str:
        self._turn_done = True
        return "Tour terminé."

    # --- état de tour -----------------------------------------------------
    @property
    def turn_done(self) -> bool:
        return getattr(self, "_turn_done", False)

    def reset_turn(self) -> None:
        self._turn_done = False
