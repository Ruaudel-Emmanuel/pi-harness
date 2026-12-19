"""Étape 1 : le modèle nu.

La couche la plus basse du harness : un client HTTP minimaliste qui sait
faire UN appel de completion à l'API Mistral, avec ou sans outils.
Tout le reste du harness s'appuie uniquement sur cette fonction.
"""
import json
import os
import urllib.error
import urllib.request
from typing import Any

from .config import Config


class ModelError(RuntimeError):
    pass


def http_post_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: int) -> dict[str, Any]:
    """POST JSON en stdlib pur (urllib) — zéro dépendance tierce."""
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:400]
        raise ModelError(f"HTTP {e.code}: {body}") from e
    except urllib.error.URLError as e:
        raise ModelError(f"Erreur réseau : {e.reason}") from e


def sanitize_message(message: dict[str, Any]) -> dict[str, Any]:
    """Retire le raisonnement interne du message assistant (patch 2026-12-19).

    Mistral 5 (reasoning_effort) peut renvoyer :
      - une clé `thinking` (blocs de raisonnement) à côté de `content` ;
      - un `content` en LISTE de blocs typés, dont des blocs `thinking`
        (ex. {"type": "thinking", "thinking": [...]}) que le harness
        affichait jusque-là tels quels dans les réponses finales
        (fuite observée dans les rapports Telegram du worker de nuit).

    Ce filtre :
      1. supprime la clé `thinking` du message ;
      2. si `content` est une liste, en extrait uniquement le texte des
         blocs (`text` / `content`), en ignorant les blocs `thinking` ;
      3. ne touche pas aux `tool_calls`.

    Comportement préservé : si `HARNESS_KEEP_THINKING=1` (debug),
    le message est renvoyé intact.
    """
    if os.environ.get("HARNESS_KEEP_THINKING") == "1":
        return message
    msg = dict(message)
    if "thinking" in msg:
        msg.pop("thinking", None)
    content = msg.get("content")
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "thinking":
                continue  # bloc de raisonnement : jamais affiché
            text = block.get("text") or block.get("content") or ""
            if isinstance(text, str) and text:
                parts.append(text)
        msg["content"] = "\n".join(parts)
    return msg


class MistralModel:
    """Un modèle nu = une fonction `chat(messages, tools) -> réponse brute`.

    Le harness ne connaît le modèle QUE par cette interface. Changer de
    fournisseur = réécrire ce fichier uniquement.
    """

    def __init__(
        self, cfg: Config, model: str | None = None, effort: str | None = None
    ) -> None:
        if not cfg.api_key:
            raise ModelError(
                "MISTRAL_API_KEY absente. Exportez-la dans votre environnement "
                "(jamais en dur dans le code)."
            )
        self.cfg = cfg
        self.model = model or cfg.model
        # reasoning_effort : envoyé uniquement si le modèle le supporte
        # (évite les erreurs 400 sur les modèles qui ne l'acceptent pas).
        self.effort = effort

    def _supports_reasoning_effort(self) -> bool:
        """Délégué au routing (prefixes configurables via HARNESS_REASONING_MODEL_PREFIXES)."""
        from .routing import supports_reasoning

        return supports_reasoning(self.model, self.cfg)

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
    ) -> dict[str, Any]:
        """Appelle l'API et renvoie le message assistant brut, sans thinking.

        Le message contient soit `content`, soit `tool_calls`, soit les deux.
        Les blocs de raisonnement (thinking) sont retirés par
        `sanitize_message` pour ne jamais fuiter dans les réponses.
        """
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
        }
        # reasoning_effort contrôle la température sur les modèles Mistral 5 :
        # on ne passe temperature que si aucun effort n'est demandé (sinon 400).
        if self.effort and self._supports_reasoning_effort():
            payload["reasoning_effort"] = self.effort
        else:
            payload["temperature"] = (
                self.cfg.temperature if temperature is None else temperature
            )
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        data = http_post_json(
            self.cfg.api_url,
            payload,
            headers={"Authorization": f"Bearer {self.cfg.api_key}"},
            timeout=self.cfg.request_timeout,
        )
        return sanitize_message(data["choices"][0]["message"])
