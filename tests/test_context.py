"""Tests de la couche contexte : rappels, estimation de tokens, compaction."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness.config import Config
from harness.conversation import Conversation
from harness.context import _estimate_tokens, build_reminder, compact_if_needed


def make_cfg(tmp: str, **env) -> Config:
    base = {"HARNESS_HOME": tmp}
    base.update(env)
    with patch.dict(os.environ, base, clear=False):
        return Config()


class FakeModel:
    """Modèle factice : aucun appel réseau pendant les tests."""

    def __init__(self):
        self.calls = 0

    def chat(self, messages, temperature=0.0):
        self.calls += 1
        return {"content": "RÉSUMÉ-FACTICE"}


class TestEstimateTokens(unittest.TestCase):
    def test_quatre_chars_par_token(self):
        self.assertEqual(_estimate_tokens([{"content": "a" * 8}]), 2)
        self.assertEqual(_estimate_tokens([{"content": "a" * 7}]), 1)
        self.assertEqual(_estimate_tokens([{"content": ""}]), 0)
        self.assertEqual(_estimate_tokens([]), 0)


class TestBuildReminder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_fichier_absent_renvoie_none(self):
        cfg = make_cfg(self.tmp.name, HARNESS_REMINDERS_FILE=str(Path(self.tmp.name) / "NON.md"))
        self.assertIsNone(build_reminder(cfg))

    def test_fichier_vide_renvoie_none(self):
        f = Path(self.tmp.name) / "AGENTS.md"
        f.write_text("   \n", encoding="utf-8")
        cfg = make_cfg(self.tmp.name, HARNESS_REMINDERS_FILE=str(f))
        self.assertIsNone(build_reminder(cfg))

    def test_contenu_encadre_dans_system(self):
        f = Path(self.tmp.name) / "AGENTS.md"
        f.write_text("Règle durable du VPS", encoding="utf-8")
        cfg = make_cfg(self.tmp.name, HARNESS_REMINDERS_FILE=str(f))
        msg = build_reminder(cfg)
        self.assertEqual(msg["role"], "system")
        self.assertIn("<rappels-durables>", msg["content"])
        self.assertIn("Règle durable du VPS", msg["content"])


class TestCompactIfNeeded(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def test_rien_a_faire_sous_le_budget(self):
        cfg = make_cfg(self.tmp.name)
        conv = Conversation(cfg)
        conv.add("user", "court")
        self.assertIsNone(compact_if_needed(cfg, conv, FakeModel()))

    def test_compaction_au_dela_du_budget(self):
        cfg = make_cfg(self.tmp.name)
        cfg.max_context_chars = 10  # budget minuscule pour forcer la compaction
        cfg.max_context_messages = 30
        conv = Conversation(cfg)
        for i in range(15):
            conv.add("user", f"message numéro {i} " + "x" * 50)
        model = FakeModel()
        resume = compact_if_needed(cfg, conv, model)
        self.assertEqual(resume, "RÉSUMÉ-FACTICE")
        self.assertEqual(model.calls, 1)
        # le résumé est réinjecté en tête, les 10 derniers messages conservés
        self.assertIn("<résumé-des-tours-précédents>", conv.messages[0]["content"])
        self.assertEqual(len(conv.messages), 11)


if __name__ == "__main__":
    unittest.main()
