"""Tests du routage des profils Mistral (18/12/2026) — aucun appel réseau."""
import os
import unittest
from unittest import mock

from harness import routing


class TestRouting(unittest.TestCase):
    def test_is_mistral_model_name(self):
        self.assertTrue(routing.is_mistral_model_name("mistral-5-0-flash"))
        self.assertTrue(routing.is_mistral_model_name("open-mistral-nemo"))
        self.assertTrue(routing.is_mistral_model_name("mistralai/ministral-8b-2512"))
        self.assertFalse(routing.is_mistral_model_name("gpt-6"))
        self.assertFalse(routing.is_mistral_model_name("deepseek-v4"))
        self.assertFalse(routing.is_mistral_model_name(""))

    def test_classify_rules(self):
        self.assertEqual(routing.classify_rules("uptime ?"), "nano-low")
        self.assertEqual(routing.classify_rules("liste les ports en écoute"), "nano-low")
        self.assertEqual(routing.classify_rules("/log 30"), "nano-low")
        self.assertEqual(routing.classify_rules("audit complet de la sécurité fail2ban"), "flash-high")
        self.assertEqual(
            routing.classify_rules("diagnostic : pourquoi n8n ne répond plus, analyse les logs"),
            "flash-high",
        )
        self.assertEqual(routing.classify_rules("fais-le avec effort max"), "flash-max")
        self.assertEqual(routing.classify_rules("raisonnement maximum stp"), "flash-max")
        self.assertIsNone(routing.classify_rules("réfléchis à la meilleure approche pour ce script"))

    def test_supports_reasoning(self):
        cfg = mock.Mock(reasoning_model_prefixes=("mistral-5",))
        self.assertTrue(routing.supports_reasoning("mistral-5-0-flash", cfg))
        self.assertTrue(routing.supports_reasoning("mistral-5-0-nano", cfg))
        self.assertFalse(routing.supports_reasoning("mistral-small-latest", cfg))

    def test_route_task_explicit(self):
        cfg = mock.Mock(routing="auto", reasoning_effort="high")
        model, effort, profile, source = routing.route_task(
            cfg, "peu importe", explicit_model="mistral-5-0-flash"
        )
        self.assertEqual((model, effort, profile, source), ("mistral-5-0-flash", "high", "manuel", "--model"))

    def test_route_task_rules(self):
        cfg = mock.Mock(routing="auto", reasoning_effort="")
        model, effort, profile, source = routing.route_task(cfg, "uptime ?")
        self.assertEqual((model, effort, profile, source), ("mistral-5-0-nano", "low", "nano-low", "regles"))

    def test_route_task_llm(self):
        cfg = mock.Mock(routing="auto", reasoning_effort="")
        with mock.patch.object(routing, "classify_llm", return_value="flash-high"):
            model, effort, profile, source = routing.route_task(cfg, "tâche floue et longue")
        self.assertEqual((model, effort, profile, source), ("mistral-5-0-flash", "high", "flash-high", "llm"))

    def test_route_task_fallback(self):
        cfg = mock.Mock(routing="auto", reasoning_effort="")
        with mock.patch.object(routing, "classify_llm", side_effect=RuntimeError("API down")):
            model, effort, profile, source = routing.route_task(cfg, "tâche floue")
        self.assertEqual((model, effort, profile, source), ("mistral-5-0-flash", "low", "flash-low", "fallback"))

    def test_route_task_off(self):
        cfg = mock.Mock(routing="off", model="mistral-small-latest", reasoning_effort="")
        model, effort, profile, source = routing.route_task(cfg, "uptime ?")
        self.assertEqual((model, profile, source), ("mistral-small-latest", "defaut", "routing=off"))

    def test_extract_json(self):
        self.assertEqual(routing._extract_json('{"profil": "flash-high"}'), {"profil": "flash-high"})
        self.assertEqual(
            routing._extract_json('texte avant {"profil": "nano-low"} texte après'),
            {"profil": "nano-low"},
        )
        self.assertIsNone(routing._extract_json("pas de json ici"))


class TestStrictMistral(unittest.TestCase):
    """Le mode strict n'accepte que l'API Mistral et les modèles Mistral."""

    def _cfg(self, **env):
        from harness.config import Config

        old = dict(os.environ)
        try:
            for k in (
                "MISTRAL_API_URL", "HARNESS_MODEL", "HARNESS_STRICT_MISTRAL",
                "HARNESS_ALLOW_NON_MISTRAL_URL", "HARNESS_HOME", "MISTRAL_API_KEY",
            ):
                os.environ.pop(k, None)
            os.environ.update(env)
            return Config()
        finally:
            os.environ.clear()
            os.environ.update(old)

    def test_strict_ok_global(self):
        cfg = self._cfg(
            MISTRAL_API_KEY="x",
            MISTRAL_API_URL="https://api.mistral.ai/v1/chat/completions",
            HARNESS_MODEL="mistral-5-0-flash",
            HARNESS_HOME="/tmp/pi-harness-test",
        )
        self.assertEqual(cfg.model, "mistral-5-0-flash")
        self.assertTrue(cfg.strict_mistral)
        self.assertEqual(cfg.routing, "auto")
        self.assertEqual(cfg.router_model, "mistral-5-0-nano")

    def test_strict_ok_eu_endpoint(self):
        cfg = self._cfg(
            MISTRAL_API_KEY="x",
            MISTRAL_API_URL="https://api.eu.mistral.ai/v1/chat/completions",
            HARNESS_MODEL="mistral-5-0-nano",
            HARNESS_HOME="/tmp/pi-harness-test",
        )
        self.assertIn("api.eu.mistral.ai", cfg.api_url)

    def test_strict_rejects_openrouter(self):
        with self.assertRaises(ValueError):
            self._cfg(
                MISTRAL_API_KEY="x",
                MISTRAL_API_URL="https://openrouter.ai/api/v1/chat/completions",
                HARNESS_MODEL="mistral-5-0-flash",
                HARNESS_HOME="/tmp/pi-harness-test",
            )

    def test_strict_rejects_non_mistral_model(self):
        with self.assertRaises(ValueError):
            self._cfg(
                MISTRAL_API_KEY="x",
                HARNESS_MODEL="gpt-6",
                HARNESS_HOME="/tmp/pi-harness-test",
            )

    def test_escape_hatch_openrouter(self):
        cfg = self._cfg(
            MISTRAL_API_KEY="x",
            MISTRAL_API_URL="https://openrouter.ai/api/v1/chat/completions",
            HARNESS_MODEL="mistral-5-0-flash",
            HARNESS_STRICT_MISTRAL="0",
            HARNESS_ALLOW_NON_MISTRAL_URL="1",
            HARNESS_HOME="/tmp/pi-harness-test",
        )
        self.assertIn("openrouter", cfg.api_url)


if __name__ == "__main__":
    unittest.main()
