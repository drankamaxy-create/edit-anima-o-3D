"""a3d — esteira de CRIACAO da animacao 3D falada pela CLI do Higgsfield (conta propria deste agent).

    python a3d.py conta status|login|logout|workspace [id]
    python a3d.py novo  "<pasta>" --roteiro "<roteiro.txt>" [--titulo "..."]
    python a3d.py custo "<pasta>"                       estima creditos de tudo que falta gerar (nao gasta)
    python a3d.py personagens "<pasta>" [--so NOME]     ficha 3D de cada personagem (imagem)
    python a3d.py cenarios    "<pasta>" [--so NOME]     cenario 3D vazio (imagem 9:16)
    python a3d.py vozes       "<pasta>" [--so N]        fala de cada cena (TTS ElevenLabs pelo Higgsfield)
    python a3d.py quadros     "<pasta>" [--so N]        1o quadro de cada cena (personagem no cenario) — so cenas seedance
    python a3d.py videos      "<pasta>" [--so N]        clipe animado de cada cena (Intone = boca na voz | Seedance = acao)
    python a3d.py montar      "<pasta>"                 junta tudo -> AVA.mp4 (1080x1920, 30 fps, voz ORIGINAL) + copy.txt
    python a3d.py status      "<pasta>"

Tudo o que gasta credito so roda com --sim (o agent pergunta antes e passa --sim depois do ok).
O login fica em <agent>/.higgsfield (separado do login global dos outros agents).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

AGENT = Path(__file__).resolve().parent.parent
HF_DIR = AGENT / ".higgsfield"
HF_ENV = dict(os.environ,
              HIGGSFIELD_CREDENTIALS_PATH=str(HF_DIR / "credentials.json"),
              HIGGSFIELD_CONFIG_PATH=str(HF_DIR / "config.json"),
              HIGGSFIELD_NO_UPDATE_CHECK="1")
W, H, FPS = 1080, 1920, 30
MEDIA_EXT = (".mp4", ".mov", ".webm", ".png", ".jpg", ".jpeg", ".webp", ".mp3", ".wav", ".m4a", ".aac", ".ogg")

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass


# ------------------------------------------------------------------ higgsfield
def hf_bin() -> str:
    for nome in ("higgsfield", "higgsfield.cmd", "hf"):
        p = shutil.which(nome)
        if p:
            return p
    raise SystemExit("[ERRO] CLI do Higgsfield nao encontrada. Rode: npm i -g @higgsfield/cli")


def hf(*args: str, check=True) -> subprocess.CompletedProcess:
    HF_DIR.mkdir(exist_ok=True)
    r = subprocess.run([hf_bin(), *args], env=HF_ENV, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        msg = (r.stderr or r.stdout).strip()
        if "Not authenticated" in msg or "Session expired" in msg:
            raise SystemExit("[LOGIN] Este agent ainda nao esta logado no Higgsfield. Rode: python a3d.py conta login")
        if "workspace" in msg.lower():
            raise SystemExit("[WORKSPACE] " + msg + "\nRode: python a3d.py conta workspace  (lista) e depois  conta workspace <id>")
        raise SystemExit(f"[ERRO higgsfield {' '.join(args[:2])}] {msg}")
    return r


def _urls(obj) -> list[str]:
    achou = []
    if isinstance(obj, dict):
        for k in ("result_url", "url", "min_result_url"):
            v = obj.get(k)
            if isinstance(v, str) and v.startswith("http") and k != "min_result_url":
                achou.append(v)
        for k, v in obj.items():
            if k in ("thumbnail_url", "min_result_url", "params"):
                continue
            achou += _urls(v)
    elif isinstance(obj, list):
        for v in obj:
            achou += _urls(v)
    elif isinstance(obj, str) and obj.startswith("http") and obj.split("?")[0].lower().endswith(MEDIA_EXT):
        achou.append(obj)
    out = []
    for u in achou:
        if u not in out:
            out.append(u)
    return out


def gerar(job: str, params: dict, saida: Path, timeout="20m") -> Path:
    """roda um job com --wait e baixa o resultado em `saida` (extensao vem da URL)."""
    args = ["generate", "create", job]
    for k, v in params.items():
        if v is None:
            continue
        for item in (v if isinstance(v, list) else [v]):
            args += [f"--{k}", str(item).lower() if isinstance(item, bool) else str(item)]
    args += ["--wait", "--wait-timeout", timeout, "--json"]
    print(f"  -> {job}: gerando {saida.stem} ...", flush=True)
    r = hf(*args)
    try:
        dado = json.loads(r.stdout)
    except json.JSONDecodeError:
        dado = re.findall(r"https?://\S+", r.stdout)
    urls = _urls(dado)
    if not urls:
        raise SystemExit(f"[ERRO] {job} terminou sem URL de resultado:\n{r.stdout[:1500]}")
    url = urls[0]
    ext = os.path.splitext(url.split("?")[0])[1] or ".bin"
    destino = saida.with_suffix(ext)
    destino.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=600) as resp, open(destino, "wb") as f:
        shutil.copyfileobj(resp, f)
    (destino.parent / (destino.stem + ".job.json")).write_text(json.dumps(dado, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"     ok: {destino.name}")
    return destino


def custo(job: str, params: dict) -> float | None:
    args = ["generate", "cost", job]
    for k, v in params.items():
        if v is None:
            continue
        for item in (v if isinstance(v, list) else [v]):
            args += [f"--{k}", str(item).lower() if isinstance(item, bool) else str(item)]
    r = hf(*args, check=False)
    m = re.search(r"([\d.]+)\s*credits?", r.stdout + r.stderr)
    if not m:
        print(f"     (sem estimativa para {job}: {(r.stderr or r.stdout).strip()[:160]})")
        return None
    return float(m.group(1))


# ------------------------------------------------------------------ projeto
def carregar(pasta: Path) -> dict:
    p = pasta / "projeto.json"
    if not p.exists():
        raise SystemExit(f"[ERRO] {p} nao existe. Comece com: python a3d.py novo \"{pasta}\" --roteiro roteiro.txt")
    return json.loads(p.read_text(encoding="utf-8"))


def salvar(pasta: Path, P: dict):
    with _TRAVA_SALVAR:
        (pasta / "projeto.json").write_text(json.dumps(P, ensure_ascii=False, indent=2), encoding="utf-8")


import threading as _th
from concurrent.futures import ThreadPoolExecutor as _Pool
_TRAVA_SALVAR = _th.RLock()
PARALELO = int(os.environ.get("A3D_PARALELO", "8"))


def em_paralelo(itens: list, fn, rotulo=lambda x: str(x)) -> None:
    """dispara TODOS os jobs no Higgsfield ao mesmo tempo (ate A3D_PARALELO); cada um salva o projeto quando volta.
    Um erro nao derruba os outros: no fim, se algum falhou, sai com erro listando quais."""
    erros = []
    def um(x):
        try:
            fn(x)
        except BaseException as e:      # SystemExit do gerar() tambem
            erros.append((rotulo(x), e))
            print(f"[ERRO] {rotulo(x)}: {e}", flush=True)
    if len(itens) <= 1:
        for x in itens:
            um(x)
    else:
        print(f"  gerando {len(itens)} ao mesmo tempo ...", flush=True)
        with _Pool(max_workers=min(PARALELO, len(itens))) as pool:
            list(pool.map(um, itens))
    if erros:
        raise SystemExit(f"[ERRO] {len(erros)} de {len(itens)} falharam: " + ", ".join(r for r, _ in erros))


def existe(pasta: Path, rel: str | None) -> bool:
    return bool(rel) and (pasta / rel).exists()


def dur(arq: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(arq)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        raise SystemExit(f"[ERRO] nao consegui ler a duracao de {arq}")


def estilo_txt(P: dict) -> str:
    return P.get("estilo_visual", "").strip()


def modelo_video(P: dict, c: dict) -> str:
    """REGRA DO DONO: video sempre Wan 3.0 (480p, 9:16). Outro modelo so' se a cena pedir explicitamente em `modelo`."""
    return c.get("modelo") or P["modelos"].get("video") or "wan3_0"


def filtro_cenas(P: dict, so: str | None) -> list[dict]:
    if not so:
        return P["cenas"]
    alvo = {int(x) for x in so.split(",")}
    return [c for c in P["cenas"] if c["n"] in alvo]


def precisa_sim(a, o_que: str, total: float | None = None):
    if not a.sim:
        extra = f" (~{total:.1f} creditos)" if total is not None else ""
        raise SystemExit(f"[PARADO] {o_que}{extra} gasta credito do Higgsfield. Confirme com a pessoa e rode de novo com --sim.")


# ------------------------------------------------------------------ jobs (params de cada etapa — um lugar so)
def _refs(pasta, item) -> list[str] | None:
    """imagens de referencia que a pessoa mandou (campo `referencias`, caminhos relativos ao projeto) — entram como --image."""
    if pasta is None:
        return None
    out = [str(pasta / r) for r in (item.get("referencias") or []) if (pasta / r).exists()]
    return out[:4] or None


def job_personagem(P, nome, ch, pasta=None):
    refs = _refs(pasta, ch)
    guia = "Follow the look of the reference image(s) closely, translated to this 3D style. " if refs else ""
    dlow = ch["descricao"].lower()
    anat = " Clean anatomical-diagram look, translucent, no skin, family-friendly." if any(w in dlow for w in ("x-ray", "raio-x", "anatomic", "skeleton", "esqueleto")) else ""
    prompt = (f"{estilo_txt(P)}. Character reference sheet of ONE character: {ch['descricao']}. {guia}{anat}"
              "Full body, front view, neutral relaxed pose, mouth closed, looking at camera, plain light-gray studio background, "
              "soft even lighting, no text, no logo, no other characters.")
    return ch.get("modelo_imagem") or P["modelos"]["imagem"], dict(prompt=prompt, aspect_ratio="3:4", image=refs)


def job_cenario(P, nome, cn, pasta=None):
    refs = _refs(pasta, cn)
    guia = "Follow the place in the reference image(s), translated to this 3D style. " if refs else ""
    prompt = (f"{estilo_txt(P)}. Empty environment, no people, no characters: {cn['descricao']}. {guia}"
              "Vertical 9:16 composition with free space in the center-bottom for a character, cinematic lighting, no text.")
    return cn.get("modelo_imagem") or P["modelos"]["imagem"], dict(prompt=prompt, aspect_ratio="9:16", image=refs)


def voz_do(P, nome):
    """a voz do personagem e' TRAVADA na 1a fala gerada: todas as falas dele (ganchos e corpo, nos 3 criativos) saem com a
    mesma voice_id/voice_type/variant. Trocar a voz depois exige --trocar-voz e refazer TODAS as falas dele."""
    ch = P["personagens"][nome]
    v = ch.get("voz") or {}
    if not v.get("voice_id"):
        raise SystemExit(f"[ERRO] personagem '{nome}' sem voz. Ponha voz.voice_id/voice_type (python a3d.py conta vozes).")
    trava = ch.get("voz_travada")
    atual = dict(voice_id=v["voice_id"], voice_type=v.get("voice_type", "preset"), variant=v.get("variant", "elevenlabs"))
    if trava and trava != atual:
        raise SystemExit(f"[VOZ] '{nome}' ja tem falas com a voz {trava['voice_id']} e o projeto agora pede {atual['voice_id']}. "
                         "Voz tem que ser CONSTANTE no criativo: volte a voz antiga, ou rode  vozes --trocar-voz --refazer --sim  "
                         "(refaz TODAS as falas desse personagem e depois os videos delas).")
    return atual


def job_voz(P, c):
    v = voz_do(P, c["personagem"])
    return "text2speech_v2", dict(prompt=c["fala"], variant=v["variant"], voice_id=v["voice_id"], voice_type=v["voice_type"])


def job_quadro(P, pasta, c):
    """o QUADRO da cena (personagem no cenario, ja' no plano e na emocao da cena) — e' a imagem que o Wan anima.
    As `referencias` da cena (foto do PRODUTO, por ex.) entram junto: o quadro respeita o que vem nelas."""
    ch = P["personagens"][c["personagem"]]
    cn = P["cenarios"][c["cenario"]]
    extra = _refs(pasta, c) or []
    produto = (" The product/props in the additional reference image(s) appear EXACTLY as in them (same shape, label and colors) — never invented. "
               if extra else "")
    prompt = (f"{estilo_txt(P)}. Single vertical 9:16 film frame. The character from the first reference ({ch['descricao']}) "
              f"inside the environment from the second reference.{produto} {c.get('acao', '')}. Camera: {c.get('camera') or 'medium shot'}. "
              "Face clearly visible and well lit, mouth closed, keep the character identical to the reference, no text, no logo.")
    return c.get("modelo_imagem") or P["modelos"]["imagem"], dict(prompt=prompt, aspect_ratio="9:16",
                                                                 image=[str(pasta / ch["imagem"]), str(pasta / cn["imagem"]), *extra])


def seg_video(P, pasta, c) -> int:
    base = dur(pasta / c["voz"]) if c.get("voz") else float(c.get("duracao", 5))
    if not c.get("voz") and c.get("fala"):
        base = max(base, len(c["fala"]) / 11.0)   # voz NATIVA do Wan: sem audio de referencia, estima a fala (~11 chars/s)
    return max(2, min(30, math.ceil(base + 0.3)))


def job_video(P, pasta, c):
    """REGRA DO DONO: Wan 3.0, 480p, 9:16. COM voz: o quadro entra como imagem de referencia e a VOZ TRAVADA como audio
    de referencia (boca na voz). SEM voz (personagem 3D sem rosto): a voz sai NATIVA do Wan — a mesma `voz_descricao`
    do personagem repetida em toda cena segura a mesma voz."""
    voz = str(pasta / c["voz"]) if c.get("voz") else None
    ch = P["personagens"].get(c.get("personagem")) or {}
    vd = str(ch.get("voz_descricao") or "").strip()
    modelo = modelo_video(P, c)
    acao = c.get("acao", "").strip()
    cam = (c.get("camera") or "").strip()
    fala_txt = str(c.get("fala") or "")
    if voz:
        falar = (f"The character speaks exactly this line in Brazilian Portuguese, lips perfectly synced to the reference audio: "
                 + chr(34) + fala_txt + chr(34) + ". ") if c.get("fala") else ""
    else:
        falar = (f"The character speaks exactly this line in Brazilian Portuguese in its own natural voice. "
                 + (vd + " " if vd else "") + chr(34) + fala_txt + chr(34) + ". ") if c.get("fala") else ""
    prompt = (f"{estilo_txt(P)}. Vertical 9:16 3D animated shot of the character and place exactly as in the reference image. "
              f"{falar}{acao}. Expressive face and body acting matching the emotion of the line. Camera: {cam or 'stable, subtle push-in'}. "
              "Keep the character design identical. No subtitles, no text, no music.")
    p = dict(prompt=prompt, aspect_ratio="9:16", resolution=P.get("resolucao", "480p"), duration=seg_video(P, pasta, c),
             image_references=[str(pasta / c["quadro"])] if c.get("quadro") else None,
             audio_references=[voz] if voz else None)
    if not voz:
        p["generate_audio"] = True
    return modelo, p


# ------------------------------------------------------------------ comandos
def cmd_conta(a):
    acao = a.acao
    if acao == "login":
        print("Abrindo o navegador para o login DESTE agent (nao mexe no login global)...", flush=True)
        r = subprocess.run([hf_bin(), "auth", "login"], env=HF_ENV)
        if r.returncode == 0:
            ws = hf("workspace", "list", check=False).stdout
            print(ws)
            ids = re.findall(r"^([0-9a-f-]{36})\s", ws, re.M)
            if len(ids) == 1:
                hf("workspace", "set", ids[0])
                print(f"workspace selecionado: {ids[0]}")
            elif ids:
                print("Mais de um workspace: rode  python a3d.py conta workspace <id>")
        return
    if acao == "logout":
        print(hf("auth", "logout", check=False).stdout)
        return
    if acao == "workspace":
        if a.valor:
            print(hf("workspace", "set", a.valor).stdout)
        else:
            print(hf("workspace", "list").stdout)
        return
    if acao == "vozes":
        print(hf("voices", "list").stdout)
        return
    r = hf("account", "status", check=False)
    txt = (r.stdout + r.stderr).strip()
    txt = re.sub(r"\S+@\S+", "<conta>", txt)
    print(txt or "sem resposta")


PARTE_RE = re.compile(r"^\s*(?:#+\s*|\[)?\s*(GANCHO\s*\d+|CORPO)\s*\]?\s*:?\s*$", re.I)


def ler_roteiro(txt: str):
    """linhas 'NOME: fala' (ou 'NOME (acao): fala'); linha sem NOME = narrador/personagem principal.
    Cabecalhos de parte numa linha sozinha: [GANCHO 1] [GANCHO 2] [GANCHO 3] [CORPO] (ou '## GANCHO 1', 'CORPO:').
    Devolve (personagem, acao, fala, parte). Sem cabecalho nenhum = tudo 'corpo' (1 criativo so')."""
    cenas, parte = [], "corpo"
    for linha in txt.splitlines():
        linha = linha.strip()
        if not linha:
            continue
        m = PARTE_RE.match(linha)
        if m:
            parte = re.sub(r"\s+", "", m.group(1).lower())       # gancho1 | corpo
            continue
        if linha.startswith("#") or linha.startswith("//"):
            continue
        m = re.match(r"^([A-Za-zÀ-ÿ0-9_ ]{1,30})(?:\s*\(([^)]*)\))?\s*:\s*(.+)$", linha)
        if m:
            cenas.append((m.group(1).strip().upper(), (m.group(2) or "").strip(), m.group(3).strip(), parte))
        else:
            cenas.append(("NARRADOR", "", linha, parte))
    return cenas


def cmd_novo(a):
    pasta = Path(a.pasta).resolve()
    if (pasta / "projeto.json").exists():
        raise SystemExit(f"[ERRO] ja existe projeto em {pasta}. Use os outros comandos (status, custo...).")
    pasta.mkdir(parents=True, exist_ok=True)
    falas = ler_roteiro(Path(a.roteiro).read_text(encoding="utf-8"))
    if not falas:
        raise SystemExit("[ERRO] roteiro vazio")
    shutil.copy2(a.roteiro, pasta / "roteiro.txt")
    modelo = json.loads((AGENT / "modelos" / "projeto.json").read_text(encoding="utf-8"))
    P = dict(modelo)
    P["titulo"] = a.titulo or pasta.name
    P["personagens"] = {n: dict(descricao="<DESCREVA: espécie/idade/roupa/cores/traços marcantes>", imagem=None,
                                voz=dict(voice_id=None, voice_type="preset", variant="elevenlabs"))
                        for n in dict.fromkeys(f[0] for f in falas)}
    P["ganchos"] = sorted({f[3] for f in falas if f[3].startswith("gancho")}, key=lambda g: int(g[6:]))
    P["cenarios"] = {"PRINCIPAL": dict(descricao="<DESCREVA o lugar>", imagem=None)}
    P["cenas"] = [dict(n=i + 1, parte=parte, personagem=nome, cenario="PRINCIPAL", fala=fala,
                       acao=acao or "<o que o personagem FAZ enquanto fala>", camera="", modelo=None, voz=None, quadro=None, video=None)
                  for i, (nome, acao, fala, parte) in enumerate(falas)]
    salvar(pasta, P)
    print(f"projeto criado: {pasta / 'projeto.json'}  ({len(falas)} cenas, personagens: {', '.join(P['personagens'])})")
    if P["ganchos"]:
        nc = sum(1 for f in falas if f[3] == "corpo")
        print(f"estrutura: {len(P['ganchos'])} ganchos + corpo de {nc} cena(s) -> {len(P['ganchos'])} criativos (mesmo corpo)")
        if not nc:
            print("AVISO: nenhuma cena no [CORPO]")
    print("Agora: descreva personagens/cenarios/acoes no projeto.json, escolha a voz e rode  custo.")


def _pendencias(pasta, P):
    tarefas = []  # (etapa, rotulo, job, params)
    for nome, ch in P["personagens"].items():
        if not existe(pasta, ch.get("imagem")):
            tarefas.append(("personagens", nome, *job_personagem(P, nome, ch, pasta)))
    for nome, cn in P["cenarios"].items():
        if not existe(pasta, cn.get("imagem")):
            tarefas.append(("cenarios", nome, *job_cenario(P, nome, cn, pasta)))
    for c in P["cenas"]:
        if c.get("fala") and not existe(pasta, c.get("voz")):
            v = (P["personagens"][c["personagem"]].get("voz") or {})
            tarefas.append(("vozes", f"cena {c['n']}", "text2speech_v2",
                            dict(prompt=c["fala"], variant=v.get("variant", "elevenlabs"),
                                 voice_id=v.get("voice_id") or "e2a2d2e6-9ed2-59cd-82af-feaa27f8a678", voice_type=v.get("voice_type", "preset"))))
        modelo = modelo_video(P, c)
        if not existe(pasta, c.get("quadro")):
            tarefas.append(("quadros", f"cena {c['n']}", c.get("modelo_imagem") or P["modelos"]["imagem"], dict(prompt="x", aspect_ratio="9:16")))
        if not existe(pasta, c.get("video")):
            tarefas.append(("videos", f"cena {c['n']}", modelo, c))
    return tarefas


def cmd_custo(a):
    pasta = Path(a.pasta).resolve()
    P = carregar(pasta)
    total, por = 0.0, {}
    sem = []
    for etapa, rot, job, params in _pendencias(pasta, P):
        if etapa == "videos":
            c = params
            seg = max(2.0, len(c.get("fala", "").split()) / 2.6)          # ~2,6 palavras/s ate' a voz existir
            if existe(pasta, c.get("voz")):
                seg = dur(pasta / c["voz"])
            v = custo(job, dict(prompt="x", aspect_ratio="9:16", resolution=P.get("resolucao", "480p"),
                                duration=max(2, min(30, math.ceil(seg + 0.3)))))
            if v is None:
                sem.append(f"{rot} ({job}, ~{seg:.0f}s) — preço sai quando a voz e as imagens existirem")
                continue
        else:
            v = custo(job, params)
            if v is None:
                sem.append(rot)
                continue
        total += v
        por[etapa] = por.get(etapa, 0) + v
    for k, v in por.items():
        print(f"  {k:12s} {v:8.2f} creditos")
    print(f"  {'TOTAL':12s} {total:8.2f} creditos (estimado)")
    for s in sem:
        print(f"  a calcular: {s}")
    print("saldo:")
    cmd_conta(argparse.Namespace(acao="status", valor=None))


def cmd_personagens(a):
    pasta = Path(a.pasta).resolve()
    P = carregar(pasta)
    alvo = [(n, ch) for n, ch in P["personagens"].items() if (not a.so or n == a.so.upper()) and (a.refazer or not existe(pasta, ch.get("imagem")))]
    if not alvo:
        return print("nada a gerar (personagens ja tem imagem; use --refazer)")
    for n, ch in alvo:
        if ch["descricao"].startswith("<"):
            raise SystemExit(f"[ERRO] descreva o personagem {n} no projeto.json antes")
    precisa_sim(a, f"{len(alvo)} imagem(ns) de personagem")
    def um(item):
        n, ch = item
        job, p = job_personagem(P, n, ch, pasta)
        arq = gerar(job, p, pasta / "personagens" / slug(n))
        ch["imagem"] = str(arq.relative_to(pasta)).replace("\\", "/")
        P2 = carregar(pasta)               # re-le na HORA de salvar: o passo paralelo (cenarios) pode ter gravado no meio
        P2["personagens"] = P["personagens"]
        salvar(pasta, P2)
    em_paralelo(alvo, um, lambda x: x[0])


def cmd_cenarios(a):
    pasta = Path(a.pasta).resolve()
    P = carregar(pasta)
    alvo = [(n, cn) for n, cn in P["cenarios"].items() if (not a.so or n == a.so.upper()) and (a.refazer or not existe(pasta, cn.get("imagem")))]
    if not alvo:
        return print("nada a gerar (cenarios ja tem imagem; use --refazer)")
    for n, cn in alvo:
        if cn["descricao"].startswith("<"):
            raise SystemExit(f"[ERRO] descreva o cenario {n} no projeto.json antes")
    precisa_sim(a, f"{len(alvo)} imagem(ns) de cenario")
    def um(item):
        n, cn = item
        job, p = job_cenario(P, n, cn, pasta)
        arq = gerar(job, p, pasta / "cenarios" / slug(n))
        cn["imagem"] = str(arq.relative_to(pasta)).replace("\\", "/")
        P2 = carregar(pasta)               # re-le na HORA de salvar: o passo paralelo (personagens) pode ter gravado no meio
        P2["cenarios"] = P["cenarios"]
        salvar(pasta, P2)
    em_paralelo(alvo, um, lambda x: x[0])


def limpa_voz(arq: Path) -> Path:
    """voz da cena = voz do video final, SEM respiro (regra do editor-video: nenhum silencio >= 0,25 s).
    Tira o silencio do comeco/fim (ficam 60/80 ms) e encurta toda pausa interna para 0,12 s ANTES de animar: como a boca e'
    animada em cima desta voz, o video ja' nasce sem pausa e nao precisa de corte depois. Grava wav 48k mono."""
    out = arq.with_name(arq.stem.replace("_bruta", "") + "_limpa.wav")
    total = dur(arq)
    r = subprocess.run(["ffmpeg", "-v", "info", "-i", str(arq), "-af", "silencedetect=n=-40dB:d=0.16", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    ini = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
    fim = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", r.stderr)]
    fim += [total] * (len(ini) - len(fim))
    # trechos de VOZ = o que sobra entre os silencios; cada pausa vira 0,12 s (0,06 de cada lado), pontas 0,06/0,08 s
    voz, cur = [], 0.0
    for a, b in zip(ini, fim):
        if a > cur:
            voz.append([cur, a])
        cur = b
    if cur < total:
        voz.append([cur, total])
    voz = [[max(0.0, a - 0.06), min(total, b + 0.06)] for a, b in voz if b - a > 0.03]
    if not voz:
        raise SystemExit(f"[ERRO] {arq.name}: nao achei voz no audio")
    voz[-1][1] = min(total, voz[-1][1] + 0.02)
    partes = "".join(f"[0:a]atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.008,afade=t=out:st={b - a - 0.008:.3f}:d=0.008[p{i}];"
                     for i, (a, b) in enumerate(voz))
    fc = partes + "".join(f"[p{i}]" for i in range(len(voz))) + f"concat=n={len(voz)}:v=0:a=1[o]"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(arq), "-filter_complex", fc, "-map", "[o]",
                    "-ar", "48000", "-ac", "1", str(out)], check=True)
    return out


def cmd_vozes(a):
    pasta = Path(a.pasta).resolve()
    P = carregar(pasta)
    if a.trocar_voz:
        # troca de voz = TODAS as falas do(s) personagem(ns) refeitas (nunca metade com uma voz e metade com outra)
        nomes = {c["personagem"] for c in filtro_cenas(P, a.so)}
        for n in nomes:
            P["personagens"][n].pop("voz_travada", None)
        alvo = [c for c in P["cenas"] if c.get("fala") and c["personagem"] in nomes
                and (P["personagens"].get(c["personagem"]) or {}).get("voz")]
        print(f"trocando a voz de {', '.join(sorted(nomes))}: {len(alvo)} fala(s) serao refeitas (e os videos delas depois)")
    else:
        alvo = [c for c in filtro_cenas(P, a.so) if c.get("fala") and (P["personagens"].get(c["personagem"]) or {}).get("voz")
                and (a.refazer or not existe(pasta, c.get("voz")))]
    if not alvo:
        return print("nada a gerar (todas as cenas tem voz — ou voz: null = voz nativa do Wan; use --refazer)")
    for c in alvo:
        voz_do(P, c["personagem"])                     # confere a trava ANTES de gastar
    precisa_sim(a, f"{len(alvo)} fala(s)")
    for c in alvo:
        job, p = job_voz(P, c)
        ch = P["personagens"][c["personagem"]]
        ch.setdefault("voz_travada", voz_do(P, c["personagem"]))
        bruto = gerar(job, p, pasta / "vozes" / f"cena_{c['n']:02d}_bruta")
        limpa = limpa_voz(bruto)
        c["voz"] = str(limpa.relative_to(pasta)).replace("\\", "/")
        c["voz_seg"] = round(dur(limpa), 3)
        c["voz_id"] = p["voice_id"]
        if a.trocar_voz:
            c["video"] = None                          # o video antigo tem a boca na voz antiga
        salvar(pasta, P)
        print(f"     cena {c['n']}: {c['voz_seg']:.2f}s")


def cmd_quadros(a):
    pasta = Path(a.pasta).resolve()
    P = carregar(pasta)
    alvo = [c for c in filtro_cenas(P, a.so)
            if a.refazer or not existe(pasta, c.get("quadro"))]
    if not alvo:
        return print("nada a gerar (todas as cenas ja tem quadro; use --refazer)")
    for c in alvo:
        for o, nome in (("personagens", c["personagem"]), ("cenarios", c["cenario"])):
            if not existe(pasta, P[o][nome].get("imagem")):
                raise SystemExit(f"[ERRO] cena {c['n']}: falta a imagem de {o[:-1]} {nome}. Rode  {o} primeiro.")
    precisa_sim(a, f"{len(alvo)} quadro(s) inicial(is)")
    def um(c):
        job, p = job_quadro(P, pasta, c)
        arq = gerar(job, p, pasta / "quadros" / f"cena_{c['n']:02d}")
        c["quadro"] = str(arq.relative_to(pasta)).replace("\\", "/")
        salvar(pasta, P)
    em_paralelo(alvo, um, lambda c: f"cena {c['n']}")


def cmd_videos(a):
    pasta = Path(a.pasta).resolve()
    P = carregar(pasta)
    alvo = [c for c in filtro_cenas(P, a.so) if a.refazer or not existe(pasta, c.get("video"))]
    if not alvo:
        return print("nada a gerar (todas as cenas tem video; use --refazer)")
    for c in alvo:
        modelo = modelo_video(P, c)
        tem_voz = (P["personagens"].get(c["personagem"]) or {}).get("voz")   # voz null = voz NATIVA do Wan: nao precisa de arquivo de voz
        if c.get("fala") and tem_voz and not existe(pasta, c.get("voz")):
            raise SystemExit(f"[ERRO] cena {c['n']} sem voz. Rode  vozes  primeiro (a boca e' animada em cima da voz).")
        if not existe(pasta, P["personagens"][c["personagem"]].get("imagem")):
            raise SystemExit(f"[ERRO] cena {c['n']}: personagem sem imagem. Rode  personagens.")
        if not existe(pasta, c.get("quadro")):
            raise SystemExit(f"[ERRO] cena {c['n']} sem quadro (a imagem que o Wan anima). Rode  quadros.")
        if tem_voz:
            voz_do(P, c["personagem"])                 # trava de voz constante (so quando ha voz ElevenLabs)
    total = 0.0
    for c in alvo:
        v = custo(modelo_video(P, c), dict(prompt="x", aspect_ratio="9:16", resolution=P.get("resolucao", "480p"),
                                           duration=seg_video(P, pasta, c)))
        total += v or 0
    precisa_sim(a, f"{len(alvo)} clipe(s) animado(s)", total)
    def um(c):
        job, p = job_video(P, pasta, c)
        arq = gerar(job, p, pasta / "videos" / f"cena_{c['n']:02d}", timeout="40m")
        c["video"] = str(arq.relative_to(pasta)).replace("\\", "/")
        c["video_modelo"] = job
        salvar(pasta, P)
    em_paralelo(alvo, um, lambda c: f"cena {c['n']}")


def _normaliza_cena(pasta: Path, c: dict, folga: float, avisos: list) -> Path:
    """video 1080x1920/30fps cortado no tamanho da VOZ (+ respiro curto); audio = voz ORIGINAL da cena (a do Wan e' jogada fora).
    Video mais curto que a voz: congela o ultimo quadro (avisa)."""
    tmp = pasta / "montagem"
    tmp.mkdir(exist_ok=True)
    v = pasta / c["video"]
    vd = dur(v)
    out = tmp / f"cena_{c['n']:02d}.mov"
    vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},fps={FPS},setsar=1,format=yuv420p")
    if c.get("voz"):
        voz = pasta / c["voz"]
        alvo = dur(voz) + folga
        if vd + 0.02 < alvo:
            avisos.append(f"cena {c['n']}: video {vd:.2f}s < voz {alvo:.2f}s -> ultimo quadro congelado {alvo - vd:.2f}s")
            vf += f",tpad=stop_mode=clone:stop_duration={alvo - vd + 0.1:.3f}"
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(v), "-i", str(voz), "-filter_complex",
               f"[0:v]{vf}[v];[1:a]apad,atrim=0:{alvo:.3f},aresample=48000[a]", "-map", "[v]", "-map", "[a]", "-t", f"{alvo:.3f}"]
    else:
        # VOZ NATIVA do Wan (voz: null): o áudio DO CLIPE é a voz — nunca anullsrc (11/12: os 3 AVAs saíram sem voz)
        alvo = float(c.get("duracao") or vd)
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(v), "-filter_complex",
               f"[0:v]{vf}[v];[0:a]apad,atrim=0:{alvo:.3f},aresample=48000[a]", "-map", "[v]", "-map", "[a]", "-t", f"{alvo:.3f}"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "14", "-c:a", "pcm_s16le", "-ac", "1", str(out)]
    subprocess.run(cmd, check=True)
    return out


def _junta(pasta: Path, destino: Path, cenas: list, partes: list) -> float:
    destino.mkdir(parents=True, exist_ok=True)
    lista = destino / "lista.txt"
    lista.write_text("".join(f"file '{p.as_posix()}'\n" for p in partes), encoding="utf-8")
    ava = destino / "AVA.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lista),
                    "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-pix_fmt", "yuv420p", "-r", str(FPS),
                    "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-movflags", "+faststart", str(ava)], check=True)
    (destino / "copy.txt").write_text("\n".join(c["fala"] for c in cenas if c.get("fala")) + "\n", encoding="utf-8")
    t, mapa = 0.0, []
    for c, p in zip(cenas, partes):
        d = dur(p)
        mapa.append(dict(n=c["n"], parte=c.get("parte", "corpo"), t0=round(t, 3), t1=round(t + d, 3),
                         personagem=c["personagem"], fala=c.get("fala", "")))
        t += d
    corpo = [m for m in mapa if m["parte"] == "corpo"]
    info = dict(cenas=mapa, corpo_t0=corpo[0]["t0"] if corpo else None, total=round(t, 3))
    (destino / "cenas_no_ava.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return t


def cmd_montar(a):
    """normaliza cada cena UMA vez e junta. Com ganchos: criativo k = [GANCHO k] + o MESMO [CORPO] (os mesmos arquivos de cena,
    byte a byte) -> criativos/C<k>/AVA.mp4 + copy.txt + cenas_no_ava.json. Sem ganchos: AVA.mp4 na pasta do projeto."""
    pasta = Path(a.pasta).resolve()
    P = carregar(pasta)
    falta = [c["n"] for c in P["cenas"] if not existe(pasta, c.get("video"))]
    if falta:
        raise SystemExit(f"[ERRO] cenas sem video: {falta}")
    for n, ch in P["personagens"].items():
        ids = {c.get("voz_id") for c in P["cenas"] if c["personagem"] == n and c.get("voz_id")}
        if len(ids) > 1:
            raise SystemExit(f"[VOZ] {n} tem falas com vozes diferentes ({len(ids)}). Voz constante: rode  vozes --trocar-voz --sim")
    folga = float(P.get("respiro_entre_cenas", 0.10))
    avisos: list = []
    norm = {c["n"]: _normaliza_cena(pasta, c, folga, avisos) for c in P["cenas"]}
    ganchos = P.get("ganchos") or []
    corpo = [c for c in P["cenas"] if c.get("parte", "corpo") == "corpo"]
    if not ganchos:
        t = _junta(pasta, pasta, P["cenas"], [norm[c["n"]] for c in P["cenas"]])
        P["ava"] = "AVA.mp4"
        salvar(pasta, P)
        for av in avisos:
            print("AVISO", av)
        return print(f"AVA pronto: {pasta / 'AVA.mp4'}  ({t:.1f}s, {len(P['cenas'])} cenas)")
    if not corpo:
        raise SystemExit("[ERRO] roteiro com ganchos mas sem [CORPO]")
    P.setdefault("criativos", {})
    for g in ganchos:
        k = int(g[6:])
        if a.criativo and k != a.criativo:
            continue
        cenas = [c for c in P["cenas"] if c.get("parte") == g] + corpo
        dest = pasta / "criativos" / f"C{k}"
        t = _junta(pasta, dest, cenas, [norm[c["n"]] for c in cenas])
        P["criativos"][f"C{k}"] = dict(ava=str((dest / "AVA.mp4").relative_to(pasta)).replace("\\", "/"),
                                      gancho=g, duracao=round(t, 2))
        print(f"criativo C{k}: gancho {k} ({len(cenas) - len(corpo)} cena(s)) + corpo ({len(corpo)}) = {t:.1f}s -> {dest / 'AVA.mp4'}")
    salvar(pasta, P)
    for av in avisos:
        print("AVISO", av)


def cmd_status(a):
    pasta = Path(a.pasta).resolve()
    P = carregar(pasta)
    ok = lambda r: "ok" if existe(pasta, r) else "--"  # noqa: E731
    print(f"{P.get('titulo')} · estilo: {estilo_txt(P)[:70]}")
    for n, ch in P["personagens"].items():
        print(f"  personagem {n:12s} imagem {ok(ch.get('imagem'))}  voz {(ch.get('voz') or {}).get('voice_id') or '--'}")
    for n, cn in P["cenarios"].items():
        print(f"  cenario    {n:12s} imagem {ok(cn.get('imagem'))}")
    for c in P["cenas"]:
        m = modelo_video(P, c)
        print(f"  cena {c['n']:2d} {c.get('parte', 'corpo'):8s} {c['personagem']:10s} {m:13s} voz {ok(c.get('voz'))} quadro {ok(c.get('quadro'))} "
              f"video {ok(c.get('video'))}  \"{c.get('fala', '')[:50]}\"")
    for n, ch in P["personagens"].items():
        ids = {c.get("voz_id") for c in P["cenas"] if c["personagem"] == n and c.get("voz_id")}
        if len(ids) > 1:
            print(f"  [VOZ] {n} tem falas com {len(ids)} vozes diferentes: refaca com  vozes --trocar-voz")
    for k, cr in (P.get("criativos") or {}).items():
        print(f"  criativo {k}: {ok(cr.get('ava'))} {cr.get('ava') or ''}")
    if not P.get("criativos"):
        print(f"  AVA: {ok(P.get('ava'))}")


def slug(s: str) -> str:
    import unicodedata
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_").lower() or "x"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sp = ap.add_subparsers(dest="cmd", required=True)
    c = sp.add_parser("conta")
    c.add_argument("acao", choices=["status", "login", "logout", "workspace", "vozes"])
    c.add_argument("valor", nargs="?")
    n = sp.add_parser("novo")
    n.add_argument("pasta")
    n.add_argument("--roteiro", required=True)
    n.add_argument("--titulo")
    for nome in ("custo", "personagens", "cenarios", "vozes", "quadros", "videos", "montar", "status"):
        s = sp.add_parser(nome)
        s.add_argument("pasta")
        s.add_argument("--so")
        s.add_argument("--sim", action="store_true", help="autoriza gastar credito")
        s.add_argument("--refazer", action="store_true")
        s.add_argument("--trocar-voz", action="store_true", help="(vozes) troca a voz travada e refaz TODAS as falas do personagem")
        s.add_argument("--criativo", type=int, help="(montar) so' este criativo (1, 2, 3)")
    a = ap.parse_args()
    globals()["cmd_" + a.cmd](a)


if __name__ == "__main__":
    main()
