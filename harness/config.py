"""Configuration centralisée, lue depuis l'environnement (jamais de secret en dur).

Le harness charge automatiquement ~/.pi-harness.env au démarrage (format
KEY=VALUE, lignes `export` acceptées) : plus besoin de sourcer le fichier
manuellement — les variables déjà présentes dans l'environnement ne sont
jamais écrasées.

PATCH 11/12/2026 : ajout des variables des outils query_db et n8n_api (CDC §3.4/§4.4).
"""
import os
from pathlib import Path
from urllib.parse import urlparse


def load_env_file(path: Path) -> None:
    """Mini-loader dotenv en stdlib. Sert surtout à reprendre la clé Mistral
    déjà présente sur le serveur sans jamais l'afficher ni la copier."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.removeprefix("export").strip()
        value = value.strip().strip("'\"")
        if key and key not in os.environ:
            os.environ[key] = value


class Config:
    """Toutes les options se surchargent par variables d'environnement."""

    def __init__(self) -> None:
        # Charger ~/.pi-harness.env avant de lire les variables.
        load_env_file(Path.home() / ".pi-harness.env")

        # --- API Mistral (étape 1 : le modèle nu) ---
        self.api_key: str = os.environ.get("MISTRAL_API_KEY", "")
        self.api_url: str = os.environ.get(
            "MISTRAL_API_URL", "https://api.mistral.ai/v1/chat/completions"
        )
        self.model: str = os.environ.get("HARNESS_MODEL", "mistral-5-0-flash")
        self.summary_model: str = os.environ.get(
            "HARNESS_SUMMARY_MODEL", "mistral-5-0-nano"
        )
        self.temperature: float = float(os.environ.get("HARNESS_TEMPERATURE", "0.2"))

        # --- Routage automatique des modèles (18/12/2026) ---
        # auto = règles déterministes -> routeur LLM nano -> fallback flash-low.
        # off  = désactive le routage (utilise HARNESS_MODEL tel quel).
        self.routing: str = os.environ.get("HARNESS_ROUTING", "auto")
        # Modèle utilisé comme routeur LLM (niveau 2 du routage).
        self.router_model: str = os.environ.get(
            "HARNESS_ROUTER_MODEL", "mistral-5-0-nano"
        )
        # Effort de raisonnement par défaut pour --model explicite.
        self.reasoning_effort: str = os.environ.get("HARNESS_REASONING_EFFORT", "")
        # Préfixes de modèles supportant reasoning_effort.
        self.reasoning_model_prefixes: tuple[str, ...] = tuple(
            p.strip()
            for p in os.environ.get(
                "HARNESS_REASONING_MODEL_PREFIXES", "mistral-5,mistral-large,magistral"
            ).split(",")
            if p.strip()
        )
        # Strict Mistral : ON par défaut. Bloque tout endpoint non-Mistral.
        self.strict_mistral: bool = os.environ.get("HARNESS_STRICT_MISTRAL", "1") == "1"
        # Escape hatch explicite (plan de secours OpenRouter, sur ordre d'Emmanuel).
        self.allow_non_mistral_url: bool = (
            os.environ.get("HARNESS_ALLOW_NON_MISTRAL_URL", "0") == "1"
        )

        # Validation stricte : si HARNESS_STRICT_MISTRAL=1, l'URL doit pointer
        # vers *.mistral.ai et le modèle doit être un modèle Mistral.
        if self.strict_mistral:
            from .routing import is_mistral_model_name

            _api_host = urlparse(self.api_url).hostname or ""
            if not (
                _api_host == "api.mistral.ai"
                or _api_host == "api.eu.mistral.ai"
                or _api_host.endswith(".mistral.ai")
            ) and not self.allow_non_mistral_url:
                raise ValueError(
                    "HARNESS_STRICT_MISTRAL=1 : MISTRAL_API_URL doit pointer vers "
                    f"*.mistral.ai (api.mistral.ai ou api.eu.mistral.ai), pas {_api_host!r}. "
                    "Plan de secours : HARNESS_STRICT_MISTRAL=0 + HARNESS_ALLOW_NON_MISTRAL_URL=1."
                )
            if not is_mistral_model_name(self.model):
                raise ValueError(
                    f"HARNESS_STRICT_MISTRAL=1 : le modèle {self.model!r} n'est pas un "
                    "modèle Mistral. Choisissez un modèle mistral-*."
                )

        # --- Espace de travail du harness ---
        base = Path(os.environ.get("HARNESS_HOME", str(Path.home() / ".pi-harness")))
        self.home: Path = base
        self.conversations_dir: Path = base / "conversations"
        self.log_file: Path = base / "harness.log"

        # --- Gardes-fous (étape 5) ---
        self.max_tool_calls: int = int(os.environ.get("HARNESS_MAX_TOOL_CALLS", "15"))
        # Commandes autorisées : whitelist stricte, tout le reste est refusé.
        self.allowed_commands: list[str] = [
            w.strip()
            for w in os.environ.get(
                "HARNESS_ALLOWED_COMMANDS",
                "ls,cat,head,tail,grep,find,du,df,free,uptime,uname,whoami,"
                "systemctl status,docker ps,docker logs,docker stats,"
                "pg_isready,psql,git status,git log,git diff,python3 --version",
            ).split(",")
            if w.strip()
        ]
        # Commandes qui demandent une confirmation interactive avant exécution.
        self.confirm_patterns: list[str] = [
            w.strip()
            for w in os.environ.get(
                "HARNESS_CONFIRM_COMMANDS", "rm,mv,systemctl restart,docker restart"
            ).split(",")
            if w.strip()
        ]
        # Fichiers/répertoires jamais lisibles ni modifiables par l'agent.
        self.blocked_paths: list[str] = [
            p.strip()
            for p in os.environ.get(
                "HARNESS_BLOCKED_PATHS",
                ".env,id_rsa,id_ed25519,shadow,sudoers,authorized_keys,"
                "known_hosts,.git-credentials,.ssh,.gnupg,.ui-token,.setup-token",
            ).split(",")
            if p.strip()
        ]
        # Racine autorisée pour read_file / write_file.
        self.files_root: Path = Path(
            os.environ.get("HARNESS_FILES_ROOT", "/")
        ).resolve()

        # --- Contexte géré (étape 8) ---
        self.max_context_messages: int = int(
            os.environ.get("HARNESS_MAX_CONTEXT_MESSAGES", "30")
        )
        # Budget approximatif en caractères (4 chars ~ 1 token) avant compaction.
        self.max_context_chars: int = int(
            os.environ.get("HARNESS_MAX_CONTEXT_CHARS", "48000")
        )

        # --- Rappels (étape 7) : fichier AGENTS.md rechargé à chaque tour ---
        self.reminders_file: Path = Path(
            os.environ.get("HARNESS_REMINDERS_FILE", "AGENTS.md")
        )

        # --- Divers ---
        self.request_timeout: int = int(os.environ.get("HARNESS_TIMEOUT", "120"))

        # --- Outils query_db / n8n_api (PATCH 11/12/2026, CDC §3.4 + §4.4) ---
        self.db_container: str = os.environ.get("HARNESS_DB_CONTAINER", "n8n_db")
        self.db_user: str = os.environ.get("HARNESS_DB_USER", "n8n")
        self.db_name: str = os.environ.get("HARNESS_DB_NAME", "n8n")
        self.db_sudo: bool = os.environ.get("HARNESS_DB_SUDO", "1") == "1"
        self.n8n_api_url: str = os.environ.get(
            "HARNESS_N8N_API_URL", "http://127.0.0.1:5678/api/v1"
        )
        self.n8n_api_key: str = os.environ.get("HARNESS_N8N_API_KEY", "")
        # L'API n8n visée doit rester strictement locale.
        _host = urlparse(self.n8n_api_url).hostname or ""
        if _host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError(
                "HARNESS_N8N_API_URL doit pointer vers 127.0.0.1/localhost, "
                f"pas {self.n8n_api_url!r}"
            )

        # --- Bibliothèque UI locale (agent gestionnaire UI, 14/12/2026) ---
        self.ui_lab_dir: str = os.environ.get("HARNESS_UI_LAB_DIR", "/home/ubuntu/ui-lab")
        self.web_get_allowed_hosts: str = os.environ.get("HARNESS_WEB_GET_ALLOWED_HOSTS", "")

        # --- Headroom : compression locale du contexte (optionnel, 21/12/2026) HEADROOM-PATCH-20261221 ---
        self.headroom: bool = os.environ.get("HARNESS_HEADROOM", "0") == "1"
        self.headroom_venv: str = os.environ.get("HARNESS_HEADROOM_VENV", "/opt/headroom-venv")
        self.headroom_min_chars: int = int(os.environ.get("HARNESS_HEADROOM_MIN_CHARS", "8000"))
        self.headroom_ccr_dir: Path = Path(
            os.environ.get("HARNESS_HEADROOM_CCR_DIR", str(base / "ccr"))
        )

        for d in (self.home, self.conversations_dir):
            d.mkdir(parents=True, exist_ok=True)

        # Le summary_model doit aussi être un modèle Mistral en mode strict
        # (compaction TOUJOURS sur le petit modèle, jamais sur Flash en principal).
        if self.strict_mistral:
            from .routing import is_mistral_model_name

            if not is_mistral_model_name(self.summary_model):
                raise ValueError(
                    f"HARNESS_STRICT_MISTRAL=1 : HARNESS_SUMMARY_MODEL {self.summary_model!r} "
                    "n'est pas un modèle Mistral."
                )
