"""Outil query_db : lecture seule de la base Postgres de n8n (ajout 11/12/2026).

Encapsule `sudo docker exec n8n_db psql ...` : la requête SQL est validée
(read-only strict) AVANT toute exécution, les tables sensibles sont bloquées,
et aucun mot de passe n'est nécessaire (socket local du conteneur en trust).

CDC : artifact CDC-pi-harness-outils-query-db-n8n-api-2026-12-11.md, §3.
"""
import os
import re
import subprocess
from typing import Callable

from .config import Config

MAX_OUTPUT = 4000  # aligné sur tools.MAX_OUTPUT (protection du contexte)
TIMEOUT_S = 30

# Tokens d'écriture interdits (word boundary, insensible à la casse).
WRITE_TOKENS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|COPY|GRANT|REVOKE|CREATE|MERGE|"
    r"CALL|DO|VACUUM|ANALYZE|REINDEX|CLUSTER|LOCK|SET|RESET|LISTEN|NOTIFY|COMMENT)\b",
    re.IGNORECASE,
)
# Tables sensibles : interdites même dans une sous-requête.
BLOCKED_TABLES = re.compile(
    r"\b(credentials_entity|auth_identity|session|user)\b", re.IGNORECASE
)
_START_OK = re.compile(r"^(SELECT|WITH|EXPLAIN)\b", re.IGNORECASE)
_COMMENT_LINE = re.compile(r"--[^\n]*")
_COMMENT_BLOCK = re.compile(r"/\*.*?\*/", re.DOTALL)
_STRING = re.compile(r"'(?:[^']|'')*'")


class RefusedQuery(Exception):
    """Levée quand la requête n'est pas strictement read-only."""


def _strip_for_check(sql: str) -> str:
    """Retire commentaires et littéraux string avant le check des tokens."""
    sql = _COMMENT_BLOCK.sub(" ", sql)
    sql = _COMMENT_LINE.sub(" ", sql)
    sql = _STRING.sub("''", sql)
    return sql


def validate_readonly(sql: str) -> str:
    """Retourne le statement nettoyé, ou lève RefusedQuery."""
    if not sql or not sql.strip():
        raise RefusedQuery("requête vide")
    if BLOCKED_TABLES.search(_strip_for_check(sql)):
        raise RefusedQuery(
            "table sensible bloquée (credentials_entity, auth_identity, session, user)"
        )
    cleaned = _strip_for_check(sql).strip().rstrip(";").strip()
    if ";" in cleaned:
        raise RefusedQuery("un seul statement autorisé (point-virgule interne détecté)")
    if not _START_OK.match(cleaned):
        raise RefusedQuery("la requête doit commencer par SELECT, WITH ou EXPLAIN")
    if WRITE_TOKENS.search(cleaned):
        raise RefusedQuery("token d'écriture détecté dans la requête")
    return cleaned


def run_query(cfg: Config, query: str, runner: Callable = subprocess.run) -> str:
    """Valide puis exécute la requête via docker exec psql. Jamais de shell."""
    try:
        stmt = validate_readonly(query)
    except RefusedQuery as e:
        return f"REFUS read-only : {e}"

    argv = ["sudo"] if getattr(cfg, "db_sudo", True) else []
    argv += [
        "docker", "exec", cfg.db_container,
        "psql", "-U", cfg.db_user, "-d", cfg.db_name,
        "-t", "-A", "-F", "|", "-c", stmt,
    ]
    env = dict(os.environ)
    env["PGOPTIONS"] = f"-c statement_timeout={TIMEOUT_S * 1000}"
    try:
        proc = runner(
            argv, capture_output=True, text=True, timeout=TIMEOUT_S, env=env, shell=False
        )
    except subprocess.TimeoutExpired:
        return f"ERREUR : timeout {TIMEOUT_S}s (statement_timeout {TIMEOUT_S}s aussi actif)"
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    if proc.returncode != 0:
        return f"ERREUR psql (exit {proc.returncode}) : {err[:1000]}"
    if len(out) > MAX_OUTPUT:
        out = out[:MAX_OUTPUT] + (
            f"\n[TRONQUÉ — {MAX_OUTPUT} car, affiner la requête avec LIMIT/OFFSET]"
        )
    return out or "(résultat vide)"
