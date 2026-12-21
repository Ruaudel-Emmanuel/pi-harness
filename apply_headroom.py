#!/usr/bin/env python3
"""apply_headroom.py — patch idempotent de pi-harness pour headroom (21/12/2026).

Branche cible : feat/headroom (jamais main). Le script :
  1. vérifie qu'il tourne depuis la racine du clone pi-harness ;
  2. back up agent.py / config.py / tools.py en .bak-20261221 ;
  3. insère les blocs headroom aux ancres EXACTES (1 occurrence requise, sinon
     AUCUNE modification sur ce fichier et statut ANCRE-MANQUANTE) ;
  4. vérifie que harness/headroom.py est présent ;
  5. py_compile les 4 fichiers ;
  6. imprime un rapport APPLY-OK / détail par fichier.

Idempotent : relancer ne change rien (marqueur HEADROOM-PATCH déjà présent).
Usage : python3 apply_headroom.py   (depuis /home/ubuntu/pi-harness)
"""
import py_compile
import shutil
import sys
from pathlib import Path

MARK = "HEADROOM-PATCH-20261221"
BAK = ".bak-20261221"

PATCHES = {
    "harness/agent.py": [
        {
            "anchor": "from .tools import ToolRegistry\n",
            "insert_after": "from .tools import ToolRegistry\nfrom .headroom import headroom_compress  # " + MARK + "\n",
        },
        {
            "anchor": (
                "        while True:\n"
                "            messages = build_context_messages(self.cfg, conv)\n"
                "            assistant_msg = self.model.chat(messages, tools=self.tools.schemas())\n"
            ),
            "replace_with": (
                "        while True:\n"
                "            messages = build_context_messages(self.cfg, conv)\n"
                "            # Headroom (optionnel) : compression locale avant l'appel API. " + MARK + "\n"
                "            messages, hr = headroom_compress(self.cfg, messages, self.model.model)\n"
                "            if hr:\n"
                "                self.hooks._log(\"headroom\", hr)\n"
                "                self.echo(f\"  ├─ 🗜 headroom : -{hr.get('tokens_saved')} tok \"\n"
                "                        f\"({hr.get('tokens_before')}→{hr.get('tokens_after')})\", style=\"dim\")\n"
                "            assistant_msg = self.model.chat(messages, tools=self.tools.schemas())\n"
            ),
        },
    ],
    "harness/config.py": [
        {
            "anchor": "        for d in (self.home, self.conversations_dir):\n",
            "insert_before": (
                "        # --- Headroom : compression locale du contexte (optionnel, 21/12/2026) " + MARK + " ---\n"
                "        self.headroom: bool = os.environ.get(\"HARNESS_HEADROOM\", \"0\") == \"1\"\n"
                "        self.headroom_venv: str = os.environ.get(\"HARNESS_HEADROOM_VENV\", \"/opt/headroom-venv\")\n"
                "        self.headroom_min_chars: int = int(os.environ.get(\"HARNESS_HEADROOM_MIN_CHARS\", \"8000\"))\n"
                "        self.headroom_ccr_dir: Path = Path(\n"
                "            os.environ.get(\"HARNESS_HEADROOM_CCR_DIR\", str(base / \"ccr\"))\n"
                "        )\n"
                "\n"
            ),
        },
    ],
    "harness/tools.py": [
        {
            "anchor": (
                "            self._tool_web_get,\n"
                "        )\n"
                "        self._turn_done = False\n"
            ),
            "replace_with": (
                "            self._tool_web_get,\n"
                "        )\n"
                "        # --- Headroom (optionnel, 21/12/2026) : outil de récupération CCR " + MARK + " ---\n"
                "        try:\n"
                "            from .headroom import headroom_enabled, headroom_retrieve\n"
                "            if headroom_enabled(self.cfg):\n"
                "                self.register(\n"
                "                    \"headroom_retrieve\",\n"
                "                    \"Récupère le contenu ORIGINAL d'un bloc compressé par headroom \"\n"
                "                    \"(référence ccr://... affichée dans le bloc compressé). \"\n"
                "                    \"Lecture seule du store CCR local.\",\n"
                "                    {\n"
                "                        \"type\": \"object\",\n"
                "                        \"properties\": {\n"
                "                            \"ref\": {\"type\": \"string\", \"description\": \"marqueur CCR, ex: ccr://a1b2c3\"},\n"
                "                        },\n"
                "                        \"required\": [\"ref\"],\n"
                "                    },\n"
                "                    lambda args: headroom_retrieve(self.cfg, args[\"ref\"]),\n"
                "                )\n"
                "        except Exception:\n"
                "            pass  # headroom absent : le harness reste 100 % stdlib\n"
                "        self._turn_done = False\n"
            ),
        },
    ],
}


def apply_one(path: Path, patches: list[dict]) -> str:
    text = path.read_text(encoding="utf-8")
    if MARK in text:
        return "DEJA-APPLIQUE"
    backup = path.with_suffix(path.suffix + BAK)
    if not backup.exists():
        shutil.copy2(path, backup)
    changed = False
    for p in patches:
        anchor = p["anchor"]
        n = text.count(anchor)
        if n != 1:
            return f"ANCHE-MANQUANTE x{n} (attendu 1) — fichier non modifié"
        if "replace_with" in p:
            text = text.replace(anchor, p["replace_with"], 1)
        elif "insert_after" in p:
            text = text.replace(anchor, p["insert_after"], 1)
        elif "insert_before" in p:
            text = text.replace(anchor, p["insert_before"] + anchor, 1)
        changed = True
    if changed:
        path.write_text(text, encoding="utf-8")
    return "PATCHE"


def main() -> int:
    root = Path.cwd()
    if not (root / "harness" / "agent.py").is_file():
        print("ERREUR: lancer depuis la racine du clone pi-harness (/home/ubuntu/pi-harness)")
        return 2
    if not (root / "harness" / "headroom.py").is_file():
        print("ERREUR: harness/headroom.py absent — déposer d'abord le contenu du zip")
        return 2
    ok = True
    for rel, patches in PATCHES.items():
        status = apply_one(root / rel, patches)
        print(f"{rel}: {status}")
        ok = ok and status in ("PATCHE", "DEJA-APPLIQUE")
    for f in ["harness/headroom.py", "harness/agent.py", "harness/config.py", "harness/tools.py"]:
        try:
            py_compile.compile(str(root / f), doraise=True)
            print(f"py_compile OK: {f}")
        except py_compile.PyCompileError as e:
            print(f"py_compile ERREUR: {f}: {e}")
            ok = False
    print("APPLY-OK" if ok else "APPLY-ECHEC")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
