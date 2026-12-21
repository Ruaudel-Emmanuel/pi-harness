"""Tests du registre d'outils : point d'entrée unique et gestion d'erreurs."""
import os
import tempfile
import unittest
from unittest.mock import patch

from harness.config import Config
from harness.guardrails import Guardrails
from harness.hooks import Hooks
from harness.tools import MAX_OUTPUT, ToolRegistry, _clip

# Ne jamais envoyer de notification Telegram pendant les tests.
NO_TG = {"TELEGRAM_BOT_TOKEN": "", "TELEGRAM_CHAT_ID": ""}


def make_registry(tmp: str, confirm="n") -> ToolRegistry:
    with patch.dict(os.environ, {"HARNESS_HOME": tmp, **NO_TG}, clear=False):
        cfg = Config()
    g = Guardrails(cfg, confirm_fn=lambda q: confirm)
    h = Hooks(cfg)
    return ToolRegistry(cfg, g, h)


class TestClip(unittest.TestCase):
    def test_texte_court_inchange(self):
        self.assertEqual(_clip("abc"), "abc")

    def test_texte_long_tronque(self):
        out = _clip("x" * (MAX_OUTPUT + 100))
        self.assertTrue(out.startswith("x" * MAX_OUTPUT))
        self.assertIn("tronqué", out)
        self.assertIn(str(MAX_OUTPUT + 100), out)


class TestRegistry(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reg = make_registry(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_outils_de_base_enregistres(self):
        noms = {s["function"]["name"] for s in self.reg.schemas()}
        self.assertEqual(
            noms,
            {
                "execute_command", "read_file", "write_file", "list_dir", "end_turn",
                "query_db", "ui_search", "n8n_api", "web_get",
            },
        )

    def test_outil_inconnu_renvoie_erreur_sans_crash(self):
        out = self.reg.execute("outil_qui_nexiste_pas", {})
        self.assertIn("outil inconnu", out)

    def test_hook_pre_tool_peut_bloquer(self):
        self.reg.hooks.pre_tool.append(lambda event: "blocked: test unitaire")
        out = self.reg.execute("end_turn", {})
        self.assertIn("refusée par un hook", out)
        self.assertIn("test unitaire", out)
        self.assertFalse(self.reg.turn_done)

    def test_end_turn_fonctionne(self):
        out = self.reg.execute("end_turn", {})
        self.assertEqual(out, "Tour terminé.")
        self.assertTrue(self.reg.turn_done)
        self.reg.reset_turn()
        self.assertFalse(self.reg.turn_done)

    def test_erreur_handler_devient_chaine_pour_le_modele(self):
        def boom(args):
            raise ValueError("panne simulée")

        self.reg.register("boom", "outil qui plante", {}, boom)
        out = self.reg.execute("boom", {})
        self.assertIn("Erreur (ValueError)", out)
        self.assertIn("panne simulée", out)

    def test_budget_non_contourne(self):
        self.reg.guardrails.cfg.max_tool_calls = 1
        self.reg.execute("end_turn", {})
        out = self.reg.execute("end_turn", {})
        self.assertIn("Budget d'outils dépassé", out)


if __name__ == "__main__":
    unittest.main()
