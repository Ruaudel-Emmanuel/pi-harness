"""Tests du wrapper headroom (sans headroom installé : stub via sys.modules)."""
import os
import sys
import time
import types
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness import headroom as H  # noqa: E402


def cfg(**kw):
    base = dict(
        headroom=True,
        headroom_venv="/nonexistent-venv",
        headroom_min_chars=8000,
        headroom_ccr_dir="/tmp/ccr-test",
    )
    base.update(kw)
    return SimpleNamespace(**base)


class FakeResult:
    def __init__(self, messages):
        self.messages = messages
        self.tokens_before = 10000
        self.tokens_after = 4000
        self.tokens_saved = 6000


def install_stub(compress_fn):
    mod = types.ModuleType("headroom")
    mod.compress = compress_fn
    mod.retrieve = lambda ref: f"ORIGINAL[{ref}]"
    sys.modules["headroom"] = mod
    return mod


class TestFallback(unittest.TestCase):
    def setUp(self):
        sys.modules.pop("headroom", None)

    def test_disabled_passthrough(self):
        c = cfg(headroom=False)
        msgs = [{"role": "user", "content": "x" * 20000}]
        out, stats = H.headroom_compress(c, msgs, "mistral-5-0-flash")
        self.assertIs(out, msgs)
        self.assertIsNone(stats)

    def test_petit_contexte_early_return(self):
        install_stub(lambda m, model=None: (_ for _ in ()).throw(AssertionError("ne doit pas appeler compress")))
        c = cfg()
        msgs = [{"role": "user", "content": "petit"}]
        out, stats = H.headroom_compress(c, msgs, "mistral-5-0-flash")
        self.assertEqual(out, msgs)
        self.assertIsNone(stats)

    def test_venv_absent_fallback(self):
        c = cfg()  # venv inexistant -> import KO
        msgs = [{"role": "tool", "content": "x" * 20000}]
        out, stats = H.headroom_compress(c, msgs, "mistral-5-0-flash")
        self.assertEqual(out, msgs)
        self.assertIsNone(stats)
        self.assertFalse(H.headroom_enabled(c))


class TestAvecStub(unittest.TestCase):
    def tearDown(self):
        sys.modules.pop("headroom", None)

    def test_compress_delegue_et_stats(self):
        def fake_compress(messages, model=None, store_dir=None):
            assert model == "mistral-5-0-flash"
            return FakeResult([{"role": m["role"], "content": "COMPRESSE"} for m in messages])
        install_stub(fake_compress)
        c = cfg()
        msgs = [{"role": "tool", "content": "y" * 20000, "tool_call_id": "t1"}]
        out, stats = H.headroom_compress(c, msgs, "mistral-5-0-flash")
        self.assertEqual(out[0]["content"], "COMPRESSE")
        self.assertEqual(stats["tokens_saved"], 6000)
        self.assertTrue(H.headroom_enabled(c))

    def test_compress_exception_fallback(self):
        def boom(messages, model=None):
            raise RuntimeError("headroom cassé")
        install_stub(boom)
        c = cfg()
        msgs = [{"role": "tool", "content": "z" * 20000}]
        out, stats = H.headroom_compress(c, msgs, "mistral-5-0-flash")
        self.assertEqual(out, msgs)  # fallback : messages tels quels
        self.assertIsNone(stats)

    def test_retrieve_ref_invalide(self):
        install_stub(lambda m, model=None: FakeResult(m))
        c = cfg()
        r = H.headroom_retrieve(c, "../../etc/passwd")
        self.assertIn("invalide", r)
        r2 = H.headroom_retrieve(c, "ccr://abc123")
        self.assertEqual(r2, "ORIGINAL[ccr://abc123]")

    def test_retrieve_sans_headroom(self):
        sys.modules.pop("headroom", None)
        c = cfg()
        r = H.headroom_retrieve(c, "ccr://abc123")
        self.assertIn("indisponible", r)


class TestPurge(unittest.TestCase):
    def test_purge_ttl_et_plafond(self):
        d = Path("/tmp/ccr-test-purge")
        if d.exists():
            for p in d.rglob("*"):
                p.unlink() if p.is_file() else None
        d.mkdir(parents=True, exist_ok=True)
        vieux = d / "vieux.bin"
        vieux.write_bytes(b"x" * 100)
        os.utime(vieux, (time.time() - 8 * 24 * 3600, time.time() - 8 * 24 * 3600))
        recent = d / "recent.bin"
        recent.write_bytes(b"y" * 100)
        c = cfg(headroom_ccr_dir=str(d))
        H._purge_ccr(c)
        self.assertFalse(vieux.exists())
        self.assertTrue(recent.exists())


if __name__ == "__main__":
    unittest.main()
