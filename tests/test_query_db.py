"""Tests hors-ligne de l'outil query_db (CDC 11/12/2026, §6 T1-T10)."""
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness import query_db  # noqa: E402

CFG = SimpleNamespace(
    db_container="n8n_db", db_user="n8n", db_name="n8n", db_sudo=True
)


class FakeProc:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def make_runner(proc=None, exc=None, capture=None):
    def runner(argv, **kwargs):
        if capture is not None:
            capture.append((argv, kwargs))
        if exc:
            raise exc
        return proc or FakeProc(stdout="1")
    return runner


class TestValidate(unittest.TestCase):
    def test_t1_select_accepte(self):
        self.assertEqual(query_db.validate_readonly("SELECT 1;"), "SELECT 1")

    def test_t2_tokens_ecriture_refuses(self):
        for q in ["INSERT INTO t VALUES (1)", "UPDATE t SET a=1", "DELETE FROM t",
                  "DROP TABLE t", "ALTER TABLE t ADD c INT", "TRUNCATE t",
                  "CREATE TABLE t (a INT)", "GRANT ALL ON t TO x", "COPY t TO '/tmp/x'"]:
            with self.assertRaises(query_db.RefusedQuery, msg=q):
                query_db.validate_readonly(q)

    def test_t3_double_statement_refuse(self):
        with self.assertRaises(query_db.RefusedQuery):
            query_db.validate_readonly("SELECT 1; DROP TABLE x;")

    def test_t4_commentaires_retires(self):
        self.assertEqual(
            query_db.validate_readonly("-- SELECT bidon\nSELECT 1 /* ok */"),
            "SELECT 1",
        )

    def test_t5_with_accepte_delete_refuse(self):
        self.assertTrue(query_db.validate_readonly("WITH x AS (SELECT 1) SELECT * FROM x"))
        with self.assertRaises(query_db.RefusedQuery):
            query_db.validate_readonly("WITH x AS (DELETE FROM t RETURNING *) SELECT * FROM x")

    def test_t6_tables_sensibles_bloquees(self):
        for t in ("credentials_entity", "user", "auth_identity", "session"):
            with self.assertRaises(query_db.RefusedQuery, msg=t):
                query_db.validate_readonly(f"SELECT * FROM {t}")
        # même en sous-requête
        with self.assertRaises(query_db.RefusedQuery):
            query_db.validate_readonly("SELECT * FROM workflow_entity WHERE id IN (SELECT id FROM credentials_entity)")

    def test_t7_litteral_string_neutralise(self):
        # 'DELETE' dans une chaîne ne doit pas déclencher de refus
        self.assertTrue(query_db.validate_readonly("SELECT 'DELETE' AS mot"))


class TestRun(unittest.TestCase):
    def test_t8_troncature(self):
        big = "x" * 5000
        r = query_db.run_query(CFG, "SELECT 1", runner=make_runner(FakeProc(stdout=big)))
        self.assertIn("[TRONQUÉ", r)
        self.assertLessEqual(len(r), query_db.MAX_OUTPUT + 200)

    def test_t9_timeout(self):
        r = query_db.run_query(
            CFG, "SELECT pg_sleep(60)",
            runner=make_runner(exc=subprocess.TimeoutExpired(cmd="psql", timeout=30)),
        )
        self.assertIn("timeout", r)

    def test_t10_exit_non_zero(self):
        r = query_db.run_query(
            CFG, "SELECT 1", runner=make_runner(FakeProc(returncode=1, stderr="boom"))
        )
        self.assertIn("ERREUR psql (exit 1)", r)
        self.assertIn("boom", r)

    def test_refus_ne_touche_pas_au_subprocess(self):
        cap = []
        r = query_db.run_query(CFG, "DELETE FROM workflow_entity", runner=make_runner(capture=cap))
        self.assertIn("REFUS", r)
        self.assertEqual(cap, [])

    def test_argv_construit_sans_shell(self):
        cap = []
        query_db.run_query(CFG, "SELECT 1", runner=make_runner(capture=cap))
        argv, kwargs = cap[0]
        self.assertEqual(argv[0], "sudo")
        self.assertIn("docker", argv)
        self.assertIn("exec", argv)
        self.assertIn("n8n_db", argv)
        self.assertIn("psql", argv)
        self.assertIn("SELECT 1", argv)
        self.assertFalse(kwargs.get("shell", False))
        self.assertIn("statement_timeout", kwargs["env"]["PGOPTIONS"])

    def test_sudo_desactive(self):
        cap = []
        cfg = SimpleNamespace(**{**CFG.__dict__, "db_sudo": False})
        query_db.run_query(cfg, "SELECT 1", runner=make_runner(capture=cap))
        argv, _ = cap[0]
        self.assertEqual(argv[0], "docker")


if __name__ == "__main__":
    unittest.main()
