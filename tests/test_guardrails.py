"""Tests des gardes-fous : la couche sécurité du harness (priorité max)."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness.config import Config
from harness.guardrails import GuardrailError, Guardrails


def make_cfg(tmp: str) -> Config:
    with patch.dict(
        os.environ, {"HARNESS_HOME": tmp, "HARNESS_FILES_ROOT": tmp}, clear=False
    ):
        return Config()


class TestCheckCommand(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_cfg(self.tmp.name)
        self.cfg.allowed_commands.append("rm")  # whitelist étendue pour tester la confirmation
        self.g = Guardrails(self.cfg, confirm_fn=lambda q: "n")

    def tearDown(self):
        self.tmp.cleanup()

    def test_commande_vide_refusee(self):
        with self.assertRaises(GuardrailError):
            self.g.check_command([])

    def test_interpreteur_shell_interdit(self):
        for shell in ("bash", "sh"):
            with self.assertRaises(GuardrailError):
                self.g.check_command([shell, "-c", "ls"])

    def test_hors_whitelist_refuse(self):
        with self.assertRaises(GuardrailError):
            self.g.check_command(["nmap", "-sS", "10.0.0.1"])

    def test_whitelistee_acceptee(self):
        self.g.check_command(["docker", "ps"])  # ne lève rien
        self.g.check_command(["ls", "/tmp"])

    def test_injection_shell_refusee(self):
        for token in ("$(whoami)", "`id`", "a|b", "a;b", "a&&b", "a>b", "a<b", "a$b"):
            with self.assertRaises(GuardrailError, msg=repr(token)):
                self.g.check_command(["ls", token])

    def test_destructive_sans_confirmation_refusee(self):
        with self.assertRaises(GuardrailError):
            self.g.check_command(["rm", "fichier.txt"])

    def test_destructive_avec_confirmation_acceptee(self):
        g = Guardrails(self.cfg, confirm_fn=lambda q: "oui")
        g.check_command(["rm", "fichier.txt"])


class TestCheckBudget(unittest.TestCase):
    def test_budget_puis_erreur_puis_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = make_cfg(tmp)
            cfg.max_tool_calls = 2
            g = Guardrails(cfg)
            g.check_budget()
            g.check_budget()
            with self.assertRaises(GuardrailError):
                g.check_budget()
            g.new_turn()
            g.check_budget()  # repart à zéro


class TestCheckPath(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_cfg(self.tmp.name)
        self.g = Guardrails(self.cfg)
        self.root = Path(self.tmp.name).resolve()

    def tearDown(self):
        self.tmp.cleanup()

    def test_chemin_dans_la_racine_accepte(self):
        p = self.g.check_path(str(self.root / "fichier.txt"))
        self.assertEqual(p, self.root / "fichier.txt")

    def test_hors_racine_refuse(self):
        with self.assertRaises(GuardrailError):
            self.g.check_path("/etc/passwd")

    def test_chemin_sensible_bloque(self):
        with self.assertRaises(GuardrailError):
            self.g.check_path(str(self.root / ".env"))
        with self.assertRaises(GuardrailError):
            self.g.check_path(str(self.root / ".ssh" / "id_rsa"))

    def test_ecriture_dans_espace_harness_interdite(self):
        home = (self.root / ".pi-harness").resolve()
        self.cfg.home = home
        with self.assertRaises(GuardrailError):
            self.g.check_path(str(home / "harness.log"), for_write=True)
        # mais la lecture y est possible
        self.g.check_path(str(home / "harness.log"), for_write=False)


class TestParseArgv(unittest.TestCase):
    def test_split_shlex(self):
        self.assertEqual(
            Guardrails.parse_argv('docker ps -a --format "{{.Names}}"'),
            ["docker", "ps", "-a", "--format", "{{.Names}}"],
        )


if __name__ == "__main__":
    unittest.main()
