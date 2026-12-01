"""Tests du chargeur de configuration (100 % stdlib, aucun appel réseau)."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from harness.config import Config, load_env_file


class TestLoadEnvFile(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env_file = Path(self.tmp.name) / ".env"

    def tearDown(self):
        self.tmp.cleanup()

    def test_fichier_absent_ne_crash_pas(self):
        load_env_file(Path(self.tmp.name) / "inexistant.env")

    def test_charge_cle_valeur_simple(self):
        self.env_file.write_text("MA_CLE=ma_valeur\n", encoding="utf-8")
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("MA_CLE", None)
            load_env_file(self.env_file)
            self.assertEqual(os.environ["MA_CLE"], "ma_valeur")

    def test_accepte_prefixe_export_et_commentaires(self):
        self.env_file.write_text(
            "# commentaire\nexport AUTRE=42\n\nVIDE=\n", encoding="utf-8"
        )
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("AUTRE", None)
            os.environ.pop("VIDE", None)
            load_env_file(self.env_file)
            self.assertEqual(os.environ["AUTRE"], "42")
            self.assertEqual(os.environ["VIDE"], "")

    def test_ne_ecrase_pas_variable_deja_definie(self):
        self.env_file.write_text("DEJA_LA=fichier\n", encoding="utf-8")
        with patch.dict(os.environ, {"DEJA_LA": "environnement"}, clear=False):
            load_env_file(self.env_file)
            self.assertEqual(os.environ["DEJA_LA"], "environnement")

    def test_valeurs_entourees_de_quotes(self):
        self.env_file.write_text('QUOTEE="avec espaces"\n', encoding="utf-8")
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("QUOTEE", None)
            load_env_file(self.env_file)
            self.assertEqual(os.environ["QUOTEE"], "avec espaces")


class TestConfig(unittest.TestCase):
    def test_surcharge_par_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(
                os.environ,
                {
                    "HARNESS_HOME": tmp,
                    "HARNESS_MAX_TOOL_CALLS": "3",
                    "HARNESS_ALLOWED_COMMANDS": "ls,uptime",
                },
                clear=False,
            ):
                cfg = Config()
                self.assertEqual(cfg.max_tool_calls, 3)
                self.assertEqual(cfg.allowed_commands, ["ls", "uptime"])
                self.assertEqual(cfg.home, Path(tmp))
                # Les répertoires de travail sont créés.
                self.assertTrue(cfg.conversations_dir.is_dir())

    def test_valeurs_par_defaut_sures(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {"HARNESS_HOME": tmp}, clear=False):
                cfg = Config()
                self.assertIn("docker ps", cfg.allowed_commands)
                self.assertIn("rm", cfg.confirm_patterns)
                self.assertIn(".env", cfg.blocked_paths)
                self.assertGreater(cfg.max_tool_calls, 0)


if __name__ == "__main__":
    unittest.main()
