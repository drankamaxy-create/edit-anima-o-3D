"""Instala o agent animacao-3d no Claude Code (~/.claude/skills/animacao-3d/SKILL.md com os caminhos desta maquina).

    python instalar.py [--darko "<pasta 2 - EDICAO PREMIUM instalada>"] [--projetos "<pasta dos projetos>"]

Precisa: Edicao Premium (Darko) ja' instalada (o .venv dela roda tudo), pasta editor-video ao lado, CLI do Higgsfield
(npm i -g @higgsfield/cli). O login do Higgsfield deste agent e' feito depois:  python bin/a3d.py conta login
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path

AGENT = Path(__file__).resolve().parent
RAIZ = AGENT.parent
SKILLS = Path.home() / ".claude" / "skills"


def acha_darko(dado: str | None) -> Path:
    if dado:
        return Path(dado)
    sk = SKILLS / "edicao-premium" / "SKILL.md"
    if sk.exists():
        m = re.search(r"\*\*Pacote:\*\*\s*`([^`]+)`", sk.read_text(encoding="utf-8"))
        if m:
            return Path(m.group(1))
    local = RAIZ / "SKILLS DARKO AUTO EDIT" / "2 - EDICAO PREMIUM"
    return local


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--darko")
    ap.add_argument("--projetos", default=str(RAIZ / "PROJETOS"))
    a = ap.parse_args()
    darko = acha_darko(a.darko)
    py = darko / ".venv" / "Scripts" / "python.exe"
    if not py.exists():
        py = darko / ".venv" / "bin" / "python"
    if not py.exists():
        raise SystemExit(f"[ERRO] Edicao Premium nao instalada em {darko} (sem .venv). Instale a pasta 2 do pacote Darko antes.")
    cfg = json.loads((darko / "config.json").read_text(encoding="utf-8")) if (darko / "config.json").exists() else {}
    trabalho = cfg.get("trabalho") or str(darko / "_trabalho")
    editor_video = RAIZ / "editor-video"
    if not (editor_video / "helpers" / "portao.py").exists():
        raise SystemExit(f"[ERRO] nao achei {editor_video}/helpers/portao.py")
    if not shutil.which("higgsfield") and not shutil.which("higgsfield.cmd"):
        print("[AVISO] CLI do Higgsfield nao esta no PATH: npm i -g @higgsfield/cli")
    projetos = Path(a.projetos)
    projetos.mkdir(parents=True, exist_ok=True)
    troca = {
        "{{AGENT}}": AGENT.as_posix(), "{{PY}}": py.as_posix(), "{{DARKO}}": darko.as_posix(),
        "{{DARKO_SKILL}}": (SKILLS / "edicao-premium").as_posix(), "{{EDITOR_VIDEO}}": editor_video.as_posix(),
        "{{TRABALHO}}": Path(trabalho).as_posix(), "{{PROJETOS}}": projetos.as_posix(),
    }
    txt = (AGENT / "SKILL.md").read_text(encoding="utf-8")
    for k, v in troca.items():
        txt = txt.replace(k, v)
    sobrou = re.findall(r"\{\{[A-Z_]+\}\}", txt)
    if sobrou:
        raise SystemExit(f"[ERRO] marcador sem valor: {sorted(set(sobrou))}")
    (AGENT / "config.local.json").write_text(json.dumps({k.strip("{}").lower(): v for k, v in troca.items()},
                                                        ensure_ascii=False, indent=1), encoding="utf-8")
    dest = SKILLS / "animacao-3d"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "SKILL.md").write_text(txt, encoding="utf-8")
    (AGENT / ".higgsfield").mkdir(exist_ok=True)
    gi = AGENT / ".gitignore"
    if not gi.exists():
        gi.write_text(".higgsfield/\n", encoding="utf-8")
    print(f"instalado: {dest / 'SKILL.md'}")
    for k, v in troca.items():
        print(f"  {k:16s} {v}")
    print("Proximo: python bin/a3d.py conta login   (login do Higgsfield SO' deste agent)  e reinicie o Claude Code.")


if __name__ == "__main__":
    main()
