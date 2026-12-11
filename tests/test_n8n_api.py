"""Tests hors-ligne de l'outil n8n_api (CDC 11/12/2026, §6 T11-T18)."""
import io
import sys
import unittest
import urllib.error
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness import n8n_api  # noqa: E402

CFG = SimpleNamespace(
    n8n_api_url="http://127.0.0.1:5678/api/v1", n8n_api_key="cle-test"
)


class FakeResp:
    def __init__(self, status=200, body=b"{}"):
        self.status = status
        self._body = body

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def make_opener(resp=None, exc=None, capture=None):
    def opener(req, timeout=None):
        if capture is not None:
            capture.append((req, timeout))
        if exc:
            raise exc
        return resp or FakeResp()
    return opener


class TestValidatePath(unittest.TestCase):
    def test_t12_endpoints_bloques(self):
        for p in ("/credentials", "/credentials/abc", "/users", "/users/me",
                  "/settings", "/audit"):
            with self.assertRaises(n8n_api.RefusedPath, msg=p):
                n8n_api.validate_path(p)

    def test_t13_path_invalide(self):
        for p in ("workflows", "/../etc/passwd", "/a b", "/x?y=1"):
            with self.assertRaises(n8n_api.RefusedPath, msg=p):
                n8n_api.validate_path(p)

    def test_ok(self):
        self.assertEqual(n8n_api.validate_path("/workflows"), "/workflows")
        self.assertEqual(n8n_api.validate_path("/executions"), "/executions")


class TestRunGet(unittest.TestCase):
    def test_t11_get_ok_cle_en_header_pas_dans_url(self):
        cap = []
        r = n8n_api.run_get(CFG, "/workflows", 5, opener=make_opener(capture=cap))
        self.assertIn("HTTP 200", r)
        req, timeout = cap[0]
        self.assertEqual(req.get_method(), "GET")
        self.assertEqual(req.headers["X-n8n-api-key"], "cle-test")
        self.assertIn("?limit=5", req.full_url)
        self.assertNotIn("cle-test", req.full_url)
        self.assertEqual(timeout, n8n_api.TIMEOUT_S)

    def test_t14_sans_cle_aucune_requete(self):
        cap = []
        cfg = SimpleNamespace(n8n_api_url=CFG.n8n_api_url, n8n_api_key="")
        r = n8n_api.run_get(cfg, "/workflows", opener=make_opener(capture=cap))
        self.assertIn("non configurée", r)
        self.assertEqual(cap, [])

    def test_t15_url_non_locale_refusee(self):
        with self.assertRaises(ValueError):
            n8n_api.check_local_url("https://evil.example.com/api/v1")
        n8n_api.check_local_url("http://127.0.0.1:5678/api/v1")
        n8n_api.check_local_url("http://localhost:5678/api/v1")

    def test_t16_http_401(self):
        err = urllib.error.HTTPError(
            "http://127.0.0.1:5678/api/v1/workflows", 401, "Unauthorized", {},
            io.BytesIO(b'{"message":"invalid key"}'),
        )
        r = n8n_api.run_get(CFG, "/workflows", opener=make_opener(exc=err))
        self.assertIn("clé API invalide", r)
        self.assertIn("401", r)

    def test_t17_troncature(self):
        big = b'{"data": "' + b"x" * 5000 + b'"}'
        r = n8n_api.run_get(CFG, "/workflows", opener=make_opener(FakeResp(200, big)))
        self.assertIn("[TRONQUÉ", r)

    def test_t18_limit_borne(self):
        cap = []
        n8n_api.run_get(CFG, "/executions", 99999, opener=make_opener(capture=cap))
        self.assertIn("?limit=1000", cap[0][0].full_url)

    def test_refus_ne_fait_pas_de_requete(self):
        cap = []
        r = n8n_api.run_get(CFG, "/credentials", opener=make_opener(capture=cap))
        self.assertIn("REFUS", r)
        self.assertEqual(cap, [])


if __name__ == "__main__":
    unittest.main()
