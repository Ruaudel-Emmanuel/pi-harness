"""Tests de la persistance de conversation (JSON sur disque)."""
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from harness.config import Config
from harness.conversation import Conversation


def make_cfg(tmp: str) -> Config:
    with patch.dict(os.environ, {"HARNESS_HOME": tmp}, clear=False):
        return Config()


class TestConversation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = make_cfg(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_ajout_et_historique(self):
        conv = Conversation(self.cfg)
        conv.add("user", "bonjour")
        conv.add("assistant", "salut")
        self.assertEqual([m["role"] for m in conv.history()], ["user", "assistant"])

    def test_save_puis_reload(self):
        conv = Conversation(self.cfg)
        conv.add("user", "question importante")
        conv.title = "titre"
        conv.token_usage = 123
        conv.save()

        conv2 = Conversation(self.cfg, conversation_id=conv.id)
        self.assertEqual(conv2.messages[0]["content"], "question importante")
        self.assertEqual(conv2.title, "titre")
        self.assertEqual(conv2.token_usage, 123)

    def test_fichier_corrompu_repart_vide(self):
        conv = Conversation(self.cfg)
        conv.add("user", "x")
        conv.save()
        conv.path.write_text("{json invalide", encoding="utf-8")
        conv2 = Conversation(self.cfg, conversation_id=conv.id)
        self.assertEqual(conv2.messages, [])

    def test_roles_invalides_filtres_au_chargement(self):
        conv = Conversation(self.cfg)
        conv.add("user", "ok")
        conv.save()
        data = json.loads(conv.path.read_text(encoding="utf-8"))
        data["messages"].append({"role": "pirate", "content": "injecté"})
        conv.path.write_text(json.dumps(data), encoding="utf-8")
        conv2 = Conversation(self.cfg, conversation_id=conv.id)
        self.assertEqual(len(conv2.messages), 1)

    def test_trim_garde_les_derniers(self):
        conv = Conversation(self.cfg)
        for i in range(5):
            conv.add("user", f"msg{i}")
        removed = conv.trim(2)
        self.assertEqual(len(removed), 3)
        self.assertEqual([m["content"] for m in conv.messages], ["msg3", "msg4"])

    def test_trim_sans_effet_si_assez_court(self):
        conv = Conversation(self.cfg)
        conv.add("user", "seul")
        self.assertEqual(conv.trim(10), [])
        self.assertEqual(len(conv.messages), 1)

    def test_auto_title_depuis_premier_message(self):
        conv = Conversation(self.cfg)
        title = conv.auto_title("Pourquoi le service web ne démarre plus aujourd'hui ?")
        self.assertTrue(title.startswith("Pourquoi le service web"))
        self.assertLessEqual(len(title), 60)
        # ne réécrit pas un titre existant
        conv.title = "Titre fixe"
        self.assertEqual(conv.auto_title("autre message"), "Titre fixe")


if __name__ == "__main__":
    unittest.main()
