"""ESTUDIO de animacao 3D — site local (http://localhost:8765) para criar pelo navegador, com VARIAS copys ao mesmo tempo.

    "<python do pacote>" servidor.py [--porta 8765]

Esteira de cada copy (cada uma e' um projeto em PROJETOS/<id>/ com estudio.json = estado do card):
  1 TRIAGEM   (Claude em 2o plano) le o texto colado bagunçado, separa FALA (ganchos/corpo) x REFERENCIA, cria o projeto,
                                    descreve personagens/cenarios/cenas e escolhe as vozes. Nao gasta credito.
  2 IMAGENS   (a3d.py, com OK)      personagens + cenarios + quadros de cada cena  -> galeria para conferir/refazer
  3 ANIMACAO  (a3d.py, com OK)      vozes (travadas) + videos Wan 3.0 480p + montar os 3 criativos
  4 EDICAO    (Claude em 2o plano) motor da Edicao Premium sem b-roll + portao, UM POR VEZ (render pesa a maquina)
Etapas 1-3 de copys diferentes rodam em paralelo; a 4 entra numa fila unica.
Credito so' e' gasto quando a pessoa clica em Aprovar (o botao mostra a estimativa).
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import mimetypes
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import unicodedata
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AQUI = Path(__file__).resolve().parent
AGENT = AQUI.parent
CFG = json.loads((AGENT / "config.local.json").read_text(encoding="utf-8"))
PY = CFG["py"]
A3D = str(AGENT / "bin" / "a3d.py")
PORTAO = str(AGENT / "bin" / "portao.py")
PROJETOS = Path(CFG["projetos"])
TRABALHO = Path(CFG["trabalho"])
SAIDA = TRABALHO / "saida"
WEB = AQUI / "web"
MAX_CLAUDE = int(os.environ.get("ESTUDIO_MAX_AGENT", os.environ.get("ESTUDIO_MAX_CLAUDE", "3")))      # sessoes de triagem em paralelo
MAX_CRIACAO = int(os.environ.get("ESTUDIO_MAX_CRIACAO", "4"))    # copys gerando no Higgsfield em paralelo

PROJETOS.mkdir(parents=True, exist_ok=True)


def _acha_drael() -> list[str] | None:
    """drael.exe e' o NODE puro; o CLI e' o drael.js ao lado dele (o .cmd so' emenda os dois).
    Sem .cmd: os argumentos nao passam por cmd.exe (nao cortam quebra de linha)."""
    for base in filter(None, [os.environ.get("LOCALAPPDATA"), os.environ.get("APPDATA")]):
        exe = Path(base) / "Drael" / "node" / "drael.exe"
        js = Path(base) / "Drael" / "drael.js"
        if exe.exists() and js.exists():
            return [str(exe), str(js)]
    cmd = shutil.which("drael.cmd") or shutil.which("drael")
    return [cmd] if cmd else None


def _acha_claude() -> list[str] | None:
    """claude.exe nativo (o claude.cmd corta argumento com quebra de linha e perde as flags seguintes)."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        exe = Path(appdata) / "npm" / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" / "claude.exe"
        if exe.exists():
            return [str(exe)]
    cmd = shutil.which("claude.exe") or shutil.which("claude")
    return [cmd] if cmd else None


# motor das sessoes automaticas (triagem/edicao): "claude" (padrao) ou "drael"
MOTOR = os.environ.get("ESTUDIO_MOTOR", "claude").strip().lower()
DRAEL_CMD = _acha_drael()
CLAUDE_CMD = _acha_claude()
NOME_MOTOR = "Drael" if MOTOR == "drael" else "Claude Code"
TRAVA = threading.RLock()
SEM_AGENT = threading.Semaphore(MAX_CLAUDE)
SEM_CRIACAO = threading.Semaphore(MAX_CRIACAO)
FILA_EDICAO: "queue.Queue[str]" = queue.Queue()
PROCESSOS: dict[str, list] = {}   # jid -> processos vivos (pode ter varios ao mesmo tempo)
ETAPAS = ["triagem", "imagens", "animacao", "edicao"]
NOMES = {"triagem": "Triagem", "imagens": "Imagens", "animacao": "Animação", "edicao": "Edição"}


# ================================================================== estado (estudio.json)
def agora() -> str:
    return dt.datetime.now().strftime("%H:%M:%S")


def slug(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:28] or "copy"


def pasta_de(jid: str) -> Path:
    p = (PROJETOS / jid).resolve()
    if PROJETOS.resolve() not in p.parents:
        raise ValueError("id invalido")
    return p


def ler_job(jid: str) -> dict:
    with TRAVA:
        return json.loads((pasta_de(jid) / "estudio.json").read_text(encoding="utf-8"))


def gravar_job(jid: str, **mud) -> dict:
    with TRAVA:
        f = pasta_de(jid) / "estudio.json"
        J = json.loads(f.read_text(encoding="utf-8"))
        etapas = mud.pop("etapas", None)
        J.update(mud)
        if etapas:
            for k, v in etapas.items():
                J["etapas"][k] = v
        J["atualizado"] = time.time()
        f.write_text(json.dumps(J, ensure_ascii=False, indent=1), encoding="utf-8")
        return J


def log(jid: str, msg: str, tipo: str = "info"):
    msg = re.sub(r"\S+@\S+\.\w+", "<conta>", str(msg)).rstrip()
    if not msg:
        return
    with TRAVA:
        f = pasta_de(jid) / "estudio.log.jsonl"
        with open(f, "a", encoding="utf-8") as h:
            h.write(json.dumps(dict(t=agora(), tipo=tipo, msg=msg[:2000]), ensure_ascii=False) + "\n")


def ler_log(jid: str, n: int = 160) -> list:
    f = pasta_de(jid) / "estudio.log.jsonl"
    if not f.exists():
        return []
    linhas = f.read_text(encoding="utf-8").splitlines()[-n:]
    out = []
    for l in linhas:
        try:
            out.append(json.loads(l))
        except json.JSONDecodeError:
            pass
    return out


def etapa(jid: str, nome: str, status: str, nota: str = ""):
    gravar_job(jid, etapas={nome: dict(status=status, nota=nota, quando=agora())})


# ================================================================== execucao
def rodar(jid: str, args: list[str], rotulo: str, cwd: str | None = None, env: dict | None = None) -> int:
    """roda um comando, manda cada linha pro log do card. Devolve o returncode."""
    log(jid, f"▶ {rotulo}", "passo")
    p = subprocess.Popen(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                         errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8", **(env or {})))
    PROCESSOS.setdefault(jid, []).append(p)
    for linha in p.stdout:
        linha = linha.rstrip()
        if linha:
            log(jid, linha, "erro" if linha.startswith(("[ERRO", "Traceback", "[VOZ]", "[LOGIN]")) else "saida")
    rc = p.wait()
    _solta(jid, p)
    return rc


def _solta(jid, p):
    with TRAVA:
        l = PROCESSOS.get(jid, [])
        if p in l:
            l.remove(p)
        if not l:
            PROCESSOS.pop(jid, None)


def a3d(jid: str, *args: str, rotulo: str) -> int:
    return rodar(jid, [PY, A3D, *args], rotulo)


def agent(jid: str, prompt: str, rotulo: str, cwd: Path) -> int:
    """sessao automatica em 2o plano (motor escolhido em ESTUDIO_MOTOR)."""
    if MOTOR == "drael":
        return _agent_drael(jid, prompt, rotulo, cwd)
    return _agent_claude(jid, prompt, rotulo, cwd)


def _agent_claude(jid: str, prompt: str, rotulo: str, cwd: Path) -> int:
    """sessao do Claude Code (CLI) em 2o plano. Streama o que ele diz/faz pro log do card."""
    exe = CLAUDE_CMD
    if not exe:
        log(jid, "[ERRO] Claude Code (claude.exe) nao encontrado", "erro")
        return 127
    # bypassPermissions: sessao AUTOMATICA — roda sem perguntar (ninguem vai responder)
    args = [*exe, "-p", "--output-format", "stream-json", "--verbose", "--permission-mode", "bypassPermissions"]
    log(jid, f"▶ {rotulo} (Claude Code)", "passo")
    # sem as variaveis de uma sessao do Claude Code que tenha aberto o servidor (senao recusa sessao aninhada)
    env = {k: v for k, v in os.environ.items() if not (k == "CLAUDECODE" or k.startswith("CLAUDE_CODE_"))}
    env["PYTHONIOENCODING"] = "utf-8"
    p = subprocess.Popen(args, cwd=str(cwd), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace", env=env)
    p.stdin.write(prompt)
    p.stdin.close()
    PROCESSOS.setdefault(jid, []).append(p)
    fim = None
    for linha in p.stdout:
        linha = linha.strip()
        if not linha:
            continue
        try:
            ev = json.loads(linha)
        except json.JSONDecodeError:
            log(jid, linha, "saida")
            continue
        tipo = ev.get("type")
        if tipo == "assistant":
            for bloco in (ev.get("message") or {}).get("content") or []:
                if bloco.get("type") == "text" and bloco.get("text", "").strip():
                    log(jid, bloco["text"].strip(), "agent")
                elif bloco.get("type") == "tool_use":
                    inp = bloco.get("input") or {}
                    resumo = inp.get("description") or inp.get("command") or inp.get("file_path") or inp.get("path") or inp.get("pattern") or ""
                    log(jid, f"{bloco.get('name')}: {str(resumo)[:220]}", "ferramenta")
        elif tipo == "result":
            fim = ev
    rc = p.wait()
    _solta(jid, p)
    if fim and (fim.get("is_error") or fim.get("subtype") not in (None, "success")):
        log(jid, f"[ERRO] sessao do Claude Code parou: {fim.get('subtype')} — {str(fim.get('result') or '')[:400]}", "erro")
        return 1
    if fim is None and rc != 0:
        log(jid, f"[ERRO] Claude Code saiu sem resultado (rc={rc})", "erro")
    return rc


def _agent_drael(jid: str, prompt: str, rotulo: str, cwd: Path) -> int:
    """sessao do Drael (CLI) em 2o plano. Streama o que ele diz/faz pro log do card."""
    exe = DRAEL_CMD
    if not exe:
        log(jid, "[ERRO] Drael (comando drael) nao encontrado no PATH", "erro")
        return 127
    # --mode bypass: sessao AUTOMATICA — roda sem perguntar (ninguem vai responder)
    args = [*exe, "-p", "--output-format", "stream", "--mode", "bypass"]
    log(jid, f"▶ {rotulo} (Drael)", "passo")
    # o prompt vai pela ENTRADA (evita .cmd cortando argumento com quebra de linha)
    p = subprocess.Popen(args, cwd=str(cwd), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, encoding="utf-8", errors="replace", env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    p.stdin.write(prompt)
    p.stdin.close()
    PROCESSOS.setdefault(jid, []).append(p)
    fim = None
    texto = []

    def despeja():
        if texto:
            log(jid, "".join(texto).strip(), "agent")
            texto.clear()

    for linha in p.stdout:
        linha = linha.strip()
        if not linha:
            continue
        try:
            ev = json.loads(linha)
        except json.JSONDecodeError:
            log(jid, linha, "saida")
            continue
        tipo = ev.get("type")
        if tipo == "text":
            texto.append(ev.get("text", ""))
        elif tipo == "tool":
            despeja()
            inp = ev.get("args") or {}
            resumo = inp.get("description") or inp.get("command") or inp.get("path") or inp.get("file_path") or inp.get("pattern") or ""
            log(jid, f"{ev.get('name')}: {str(resumo)[:220]}", "ferramenta")
        elif tipo == "end":
            despeja()
            fim = ev
    rc = p.wait()
    _solta(jid, p)
    if fim and (fim.get("refused") or fim.get("stopped") not in (None, "end_turn")):
        log(jid, f"[ERRO] sessao do Drael parou: {fim.get('stopped') or 'recusou'} \u2014 {str(fim.get('refused') or '')[:400]}", "erro")
        return 1
    return rc


def custo(jid: str) -> dict:
    r = subprocess.run([PY, A3D, "custo", str(pasta_de(jid))], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    out = {}
    for k, v in re.findall(r"^\s+(\w+)\s+([\d.]+) creditos", r.stdout, re.M):
        out[k.lower()] = float(v)
    m = re.search(r"(\d[\d.]*) credits", r.stdout)
    if m:
        out["saldo"] = float(m.group(1))
    return out


# ================================================================== prompts do agent
def prompt_triagem(jid: str, pasta: Path) -> str:
    refs = sorted(p.name for p in (pasta / "referencias").glob("*") if p.is_file())
    return f"""Voce e' o agent de ANIMACAO 3D (skill animacao-3d). Leia ANTES o arquivo de regras: {Path.home().as_posix()}/.claude/skills/animacao-3d/SKILL.md
e siga as regras dele. Esta e' uma sessao AUTOMATICA disparada pelo Estudio (site): ninguem vai responder perguntas — decida sozinho,
com bom senso, e registre as decisoes. NAO gaste credito: nunca rode nada com --sim.

TAREFA: TRIAGEM da copy do projeto na pasta atual ({pasta.as_posix()}).
1. Leia `bruto.txt`: e' um texto colado BAGUNÇADO que mistura (a) a COPY FALADA (o que os personagens dizem: ganchos e corpo),
   (b) REFERENCIAS (como e' o personagem, estilo, cenario, tom, links, exemplos) e (c) INSTRUCOES de direcao (por criativo ou
   gerais). Separe com cuidado: so' entra na fala o que e' para ser DITO em voz alta. Titulos, rotulos ("gancho 1:", "copy:",
   "obs:"), emojis, links e explicacoes NUNCA entram na fala. Respeite o texto falado palavra por palavra (nao reescreva a copy;
   so' corrija erro de digitacao obvio). A fala e' SEMPRE em portugues do Brasil, exatamente como a copy — NUNCA traduza nem
   passe pro ingles (ingles e' so' pros campos internos: descricao, estilo_visual, acao, camera).
   Imagens de referencia mandadas: {refs or "nenhuma"} (na pasta `referencias/`; abra e olhe cada uma).
2. Escreva `roteiro.txt` no formato do SKILL.md: [GANCHO 1] [GANCHO 2] [GANCHO 3] [CORPO], uma fala por linha
   `NOME (o que faz): fala`. Fala longa (> ~2 frases ou > ~8 s) = quebre em 2-3 linhas (cada linha vira uma cena). Se a copy tiver
   so' um texto sem ganchos, use so' [CORPO]. Se tiver mais ou menos de 3 ganchos, use os que existirem.
3. Rode: "{PY}" "{A3D}" novo "{pasta.as_posix()}" --roteiro roteiro.txt --titulo "<titulo curto>"
   (se ja' existir projeto.json de uma triagem anterior, apague-o antes).
4. Edite `projeto.json`:
   - `estilo_visual` (em ingles) a partir das referencias; sem referencia, mantenha o padrao.
   - cada personagem: `descricao` (ingles, especifica e fixa: especie/idade, rosto, cabelo, roupa, cores, traco marcante);
     se houver imagem de referencia dele, `referencias: ["referencias/<arquivo>"]`.
   - `voz`: identifique na copy se quem narra e' HOMEM ou MULHER e escolha UMA voz por personagem — de preferencia
     JÁ CLONADA (`element`) desse genero (rode "{PY}" "{A3D}" conta vozes); sem clone que combine, `preset` que combine.
     `variant: "elevenlabs"`. Personagens diferentes = vozes diferentes. PERSONAGEM 3D SEM ROSTO (esqueleto, criatura…):
     `voz: null` + `voz_descricao` (a voz NATIVA do Wan 3.0 fala por ele; a mesma descricao em todas as cenas = a mesma voz).
   - `cenarios`: 1 a 3 lugares (ingles), cada cena aponta pra um; imagem de referencia de lugar vai em `referencias`.
   - PRODUTO: a foto do produto (embalagem/frasco) vai em `referencias` de CADA cena em que ele aparece — o quadro entra
     com a foto como referencia e o produto sai IGUAL ao da foto (nao inventado) — E no `referencias` do CENARIO em que o
     produto aparece (a imagem do cenario tambem segue a foto). Descreva o produto no `estilo_visual`.
   - cada cena: `acao` (ingles: gesto, emocao, olhar — seguindo as instrucoes daquele criativo/gancho) e `camera` (plano). Alterne
     planos entre cenas. `modelo` fica null (Wan 3.0 480p e' regra fixa).
5. Escreva `triagem.json` (UTF-8) assim:
   {{"titulo": "...", "resumo": "2-3 linhas do que e' o video",
     "fala": {{"gancho1": "...", "gancho2": "...", "gancho3": "...", "corpo": "..."}},
     "referencias": ["cada referencia que voce usou, curta"],
     "ignorado": ["o que estava no texto e voce NAO usou, e por que"],
     "decisoes": ["voz escolhida pra cada personagem e por que", "outras suposicoes"],
     "duvidas": ["so' se algo for realmente ambiguo"],
     "avisos": ["riscos da copy, ex.: promessa de saude/resultado que Meta/TikTok costumam barrar — so' avise, NAO pare e NAO mude a fala"]}}
   Nunca pare para pedir confirmacao: se faltar permissao para algo, registre em "duvidas" e siga com o resto.
6. Rode "{PY}" "{A3D}" status "{pasta.as_posix()}" e termine com 1 linha de resumo.
"""


def base_edicao(jid: str) -> str:
    """id base das pastas em trabalho/edicoes: UNICO por projeto (antes era jid[:14] e copys do mesmo lote colidiam).
    estudio.json pode fixar `base_edicao` (ex.: para continuar uma edicao ja' comecada)."""
    import hashlib
    try:
        fixo = ler_job(jid).get("base_edicao")
    except Exception:
        fixo = None
    if fixo:
        return fixo
    limpo = re.sub(r"[^0-9a-z]", "", jid.lower())
    return limpo[:10] + hashlib.sha1(jid.encode("utf-8")).hexdigest()[:6]


def prompt_edicao(jid: str, pasta: Path) -> str:
    return f"""Voce e' o agent de ANIMACAO 3D (skill animacao-3d). Leia ANTES {Path.home().as_posix()}/.claude/skills/animacao-3d/SKILL.md
(e a sabedoria do Darko pelo PASSO 0) e siga as regras. Sessao AUTOMATICA do Estudio: ninguem responde perguntas, decida sozinho.
Nao gere nada no Higgsfield (a animacao ja' esta pronta) e nunca rode a3d.py com --sim.
PROIBIDO `ATRAS` (palavra atras do personagem): ele liga o recorte quadro a quadro (matte), que pesa demais. Nenhum overlay
'behind' no plano; se um plano antigo tiver ATRAS, TIRE (troque por KIN).

TAREFA: PASSO 4 e PASSO 5 do SKILL.md para o projeto em {pasta.as_posix()} — editar e conferir TODOS os criativos de
`projeto.json` -> `criativos` (ou o AVA.mp4 unico se nao houver criativos). Use o id base "{base_edicao(jid)}" (UNICO deste projeto — nunca use o id de outro projeto).
Se ja' existirem pastas/planos desse id em trabalho/edicoes ou mp4 de uma tentativa anterior, APROVEITE: confira o que ja' foi feito
(laudos, alertas como PISCADA) e continue dali, sem refazer do zero o que ja' passou.
Siga a ordem: preparar cada criativo (--decup nenhuma) -> UM plano unico a partir de {AGENT.as_posix()}/modelos/plan_animacao.py
(ganchoK() + corpo() igual nos 3, manchetes com **ZS) -> rodar o plano de cada criativo -> render de cada um (UM POR VEZ, nunca em
paralelo) -> portao.py com --plano e --ajustar-volume em cada um. Reprovou = conserte e renderize de novo (no maximo 3 tentativas
por criativo). Olhe as folhas de quadros.
ANTES do 1o render, faca uma PREVIA de poucos quadros (engine/render.py plan.json f0 f1 out.mp4) nos momentos das manchetes
e confira rosto livre + zona segura: render inteiro reprovado custa minutos. Quando terminar e escrever entrega.json, ENCERRE
(nao agende nada, nao espere nada).
No fim escreva {pasta.as_posix()}/entrega.json (UTF-8):
  {{"criativos": [{{"nome": "C1", "mp4": "<caminho absoluto>", "folha": "<png do portao>", "portao": "PASSOU"|"REPROVOU",
                   "duracao": 14.8, "notas": "..."}}], "identidade": "...", "resumo": "..."}}
e anote no {AGENT.as_posix()}/DIARIO.md qualquer licao nova (1 linha).
"""


# ================================================================== esteira
def job_triagem(jid: str):
    pasta = pasta_de(jid)
    with SEM_AGENT:
        etapa(jid, "triagem", "rodando", "lendo o texto e separando fala x referência")
        gravar_job(jid, status="rodando")
        try:
            for f in ("projeto.json", "triagem.json"):
                if (pasta / f).exists() and ler_job(jid).get("refazendo_triagem"):
                    (pasta / f).unlink()
            rc = agent(jid, prompt_triagem(jid, pasta), "Triagem da copy", pasta)
            ok = rc == 0 and (pasta / "projeto.json").exists()
            if not ok:
                etapa(jid, "triagem", "erro", "a triagem não terminou — veja o registro")
                gravar_job(jid, status="erro")
                return
            c = custo(jid)
            etapa(jid, "triagem", "feito", "fala e referências separadas")
            etapa(jid, "imagens", "aguardando", "aprove para gerar personagens, cenários e quadros")
            gravar_job(jid, status="aguardando", custo=c, refazendo_triagem=False)
            if ler_job(jid).get("automatico"):
                threading.Thread(target=job_imagens, args=(jid,), daemon=True).start()
        except Exception:
            log(jid, traceback.format_exc(), "erro")
            etapa(jid, "triagem", "erro", "falha inesperada")
            gravar_job(jid, status="erro")


def job_imagens(jid: str, refazer: dict | None = None):
    pasta = str(pasta_de(jid))
    with SEM_CRIACAO:
        etapa(jid, "imagens", "rodando", "gerando imagens no Higgsfield")
        gravar_job(jid, status="rodando")
        try:
            if refazer:
                rc = a3d(jid, refazer["cmd"], pasta, "--so", str(refazer["alvo"]), "--refazer", "--sim",
                         rotulo=f"Refazendo {refazer['cmd']} {refazer['alvo']}")
                if refazer["cmd"] in ("personagens", "cenarios") and rc == 0:
                    log(jid, "o quadro das cenas desse personagem/cenário pode ser refeito na galeria", "info")
            else:
                # personagens e cenarios ao MESMO tempo; depois todos os quadros de uma vez (cada a3d ja paraleliza por dentro)
                rcs = {}
                ts = [threading.Thread(target=lambda c=c: rcs.__setitem__(c, a3d(jid, c, pasta, "--sim", rotulo=f"Gerando {c}")))
                      for c in ("personagens", "cenarios")]
                [t.start() for t in ts]
                [t.join() for t in ts]
                rc = max(rcs.values() or [0])
                if not rc:
                    rc = a3d(jid, "quadros", pasta, "--sim", rotulo="Gerando os quadros de todas as cenas")
            if rc:
                etapa(jid, "imagens", "erro", "erro ao gerar imagens — veja o registro")
                gravar_job(jid, status="erro")
                return
            etapa(jid, "imagens", "feito", "confira a galeria (refaça o que não ficou bom)")
            etapa(jid, "animacao", "aguardando", "aprove para gerar vozes, vídeos Wan 3.0 e montar")
            gravar_job(jid, status="aguardando", custo=custo(jid))
            if ler_job(jid).get("automatico") and not refazer:
                threading.Thread(target=job_animacao, args=(jid,), daemon=True).start()
        except Exception:
            log(jid, traceback.format_exc(), "erro")
            etapa(jid, "imagens", "erro", "falha inesperada")
            gravar_job(jid, status="erro")


def job_animacao(jid: str, refazer_cena: int | None = None):
    pasta = str(pasta_de(jid))
    with SEM_CRIACAO:
        etapa(jid, "animacao", "rodando", "vozes + vídeos Wan 3.0 480p")
        gravar_job(jid, status="rodando")
        try:
            if refazer_cena:
                passos = [("videos", "--so", str(refazer_cena), "--refazer", "--sim")]
            else:
                passos = [("vozes", "--sim"), ("videos", "--sim")]
            for p in passos:
                if a3d(jid, p[0], pasta, *p[1:], rotulo=f"Gerando {p[0]}" + (f" (cena {refazer_cena})" if refazer_cena else "")):
                    etapa(jid, "animacao", "erro", f"erro em {p[0]} — veja o registro")
                    gravar_job(jid, status="erro")
                    return
            if a3d(jid, "montar", pasta, rotulo="Montando os criativos (mesmo corpo, gancho diferente)"):
                etapa(jid, "animacao", "erro", "erro ao montar — veja o registro")
                gravar_job(jid, status="erro")
                return
            etapa(jid, "animacao", "feito", "criativos montados — confira os clipes")
            etapa(jid, "edicao", "aguardando", "aprove para editar (motor premium, sem b-roll)")
            gravar_job(jid, status="aguardando", custo=custo(jid))
            if ler_job(jid).get("automatico") and not refazer_cena:
                pedir_edicao(jid)
        except Exception:
            log(jid, traceback.format_exc(), "erro")
            etapa(jid, "animacao", "erro", "falha inesperada")
            gravar_job(jid, status="erro")


def pedir_edicao(jid: str):
    na_fila = FILA_EDICAO.qsize()
    etapa(jid, "edicao", "na_fila", f"na fila de edição ({na_fila} antes)" if na_fila else "começando")
    gravar_job(jid, status="na_fila")
    FILA_EDICAO.put(jid)


def trabalhador_edicao():
    """UMA edicao por vez (o render come a maquina inteira)."""
    while True:
        jid = FILA_EDICAO.get()
        try:
            pasta = pasta_de(jid)
            etapa(jid, "edicao", "rodando", "editando e renderizando os criativos")
            gravar_job(jid, status="rodando")
            rc = agent(jid, prompt_edicao(jid, pasta), "Edição dos criativos", pasta)
            ent = pasta / "entrega.json"
            if rc == 0 and ent.exists():
                E = json.loads(ent.read_text(encoding="utf-8"))
                ok = all(c.get("portao") == "PASSOU" for c in E.get("criativos", []))
                etapa(jid, "edicao", "feito" if ok else "erro", "entregue — todos PASSARAM no portão" if ok
                      else "entregue com reprovação no portão — veja as notas")
                gravar_job(jid, status="pronto" if ok else "erro", custo=custo(jid))
            else:
                etapa(jid, "edicao", "erro", "a edição não terminou — veja o registro")
                gravar_job(jid, status="erro")
        except Exception:
            log(jid, traceback.format_exc(), "erro")
            etapa(jid, "edicao", "erro", "falha inesperada")
            gravar_job(jid, status="erro")
        finally:
            FILA_EDICAO.task_done()


# ================================================================== API
def novo_job(texto: str, titulo: str, anexos: list, automatico: bool) -> str:
    base = slug(titulo or texto.strip().split("\n")[0][:40])
    jid = f"{dt.datetime.now():%m%d-%H%M%S}-{base}"
    pasta = PROJETOS / jid
    (pasta / "referencias").mkdir(parents=True)
    (pasta / "bruto.txt").write_text(texto, encoding="utf-8")
    for a in anexos or []:
        nome = re.sub(r"[^\w.\- ]+", "_", a.get("nome", "ref.png"))[:80]
        dado = a.get("dados", "")
        if "," in dado:
            dado = dado.split(",", 1)[1]
        (pasta / "referencias" / nome).write_bytes(base64.b64decode(dado))
    J = dict(id=jid, titulo=titulo or base, criado=time.time(), atualizado=time.time(), status="rodando", automatico=automatico,
             etapas={e: dict(status="pendente", nota="", quando="") for e in ETAPAS}, custo={})
    (pasta / "estudio.json").write_text(json.dumps(J, ensure_ascii=False, indent=1), encoding="utf-8")
    log(jid, f"copy recebida ({len(texto)} caracteres, {len(anexos or [])} imagem(ns) de referência)", "info")
    threading.Thread(target=job_triagem, args=(jid,), daemon=True).start()
    return jid


def rel(pasta: Path, p: str | None) -> str | None:
    if not p:
        return None
    f = (pasta / p) if not Path(p).is_absolute() else Path(p)
    return f"/arquivo?p={urllib.parse.quote(f.as_posix())}&v={int(f.stat().st_mtime) if f.exists() else 0}" if f.exists() else None


def detalhe(jid: str) -> dict:
    pasta = pasta_de(jid)
    J = ler_job(jid)
    for nome in ("projeto", "triagem", "entrega"):
        f = pasta / f"{nome}.json"
        if f.exists():
            try:
                J[nome] = json.loads(f.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                J[nome] = None
    P = J.get("projeto")
    if P:
        for ch in P.get("personagens", {}).values():
            ch["url"] = rel(pasta, ch.get("imagem"))
            ch["refs_url"] = [rel(pasta, r) for r in ch.get("referencias") or []]
        for cn in P.get("cenarios", {}).values():
            cn["url"] = rel(pasta, cn.get("imagem"))
        for c in P.get("cenas", []):
            c["quadro_url"] = rel(pasta, c.get("quadro"))
            c["video_url"] = rel(pasta, c.get("video"))
            c["voz_url"] = rel(pasta, c.get("voz"))
        for cr in (P.get("criativos") or {}).values():
            cr["url"] = rel(pasta, cr.get("ava"))
    if J.get("entrega"):
        for c in J["entrega"].get("criativos", []):
            c["url"] = rel(pasta, c.get("mp4"))
            c["folha_url"] = rel(pasta, c.get("folha"))
    J["refs"] = [dict(nome=p.name, url=rel(pasta, f"referencias/{p.name}")) for p in sorted((pasta / "referencias").glob("*"))]
    J["log"] = ler_log(jid)
    J["rodando_agora"] = bool(PROCESSOS.get(jid))
    return J


def lista() -> list:
    out = []
    for f in sorted(PROJETOS.glob("*/estudio.json"), key=lambda f: f.stat().st_mtime, reverse=True):
        try:
            J = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        P = None
        pf = f.parent / "projeto.json"
        if pf.exists():
            try:
                P = json.loads(pf.read_text(encoding="utf-8"))
            except Exception:
                pass
        capa = None
        if P:
            for ch in P.get("personagens", {}).values():
                capa = capa or rel(f.parent, ch.get("imagem"))
        ultimo = (ler_log(J["id"], 1) or [{}])[-1].get("msg", "")
        out.append(dict(id=J["id"], titulo=(P or {}).get("titulo") or J.get("titulo"), status=J["status"], etapas=J["etapas"],
                        capa=capa, ultimo=ultimo[:140], automatico=J.get("automatico"), atualizado=J.get("atualizado"),
                        criativos=len((P or {}).get("criativos") or {}) or len((P or {}).get("ganchos") or []) or (1 if P else 0)))
    return out


def acao(jid: str, d: dict) -> dict:
    a = d.get("acao")
    J = ler_job(jid)
    if a == "excluir":
        for p in list(PROCESSOS.get(jid, [])):
            p.kill()
        shutil.rmtree(pasta_de(jid), ignore_errors=True)
        return dict(ok=True)
    if J["status"] == "rodando" and a not in ("parar", "automatico"):
        raise ValueError("esta copy já está rodando — espere terminar")
    if a == "imagens":
        threading.Thread(target=job_imagens, args=(jid,), daemon=True).start()
    elif a == "animacao":
        threading.Thread(target=job_animacao, args=(jid,), daemon=True).start()
    elif a == "edicao":
        pedir_edicao(jid)
    elif a == "refazer_imagem":       # {cmd: personagens|cenarios|quadros, alvo: NOME|n}
        if d.get("cmd") not in ("personagens", "cenarios", "quadros"):
            raise ValueError("refazer o que?")
        threading.Thread(target=job_imagens, args=(jid, dict(cmd=d["cmd"], alvo=d["alvo"])), daemon=True).start()
    elif a == "refazer_video":
        threading.Thread(target=job_animacao, args=(jid, int(d["alvo"])), daemon=True).start()
    elif a == "triagem":
        gravar_job(jid, refazendo_triagem=True)
        threading.Thread(target=job_triagem, args=(jid,), daemon=True).start()
    elif a == "automatico":
        gravar_job(jid, automatico=bool(d.get("valor")))
    elif a == "parar":
        ps = list(PROCESSOS.get(jid, []))
        for p in ps:
            p.kill()
        if ps:
            log(jid, "parado pela pessoa", "erro")
    else:
        raise ValueError(f"ação desconhecida: {a}")
    return dict(ok=True)


def salvar_projeto(jid: str, mud: dict) -> dict:
    """edicoes leves feitas pelo site: descricao de personagem/cenario, voz, acao/camera/fala de cena, estilo."""
    pasta = pasta_de(jid)
    f = pasta / "projeto.json"
    with TRAVA:
        P = json.loads(f.read_text(encoding="utf-8"))
        for k in ("estilo_visual",):
            if k in mud:
                P[k] = mud[k]
        for n, ch in (mud.get("personagens") or {}).items():
            alvo = P["personagens"].get(n)
            if alvo is not None:
                for k in ("descricao", "voz"):
                    if k in ch:
                        alvo[k] = ch[k]
        for n, cn in (mud.get("cenarios") or {}).items():
            if n in P["cenarios"] and "descricao" in cn:
                P["cenarios"][n]["descricao"] = cn["descricao"]
        for c in mud.get("cenas") or []:
            for alvo in P["cenas"]:
                if alvo["n"] == c.get("n"):
                    for k in ("acao", "camera", "fala", "cenario"):
                        if k in c:
                            alvo[k] = c[k]
        f.write_text(json.dumps(P, ensure_ascii=False, indent=2), encoding="utf-8")
    gravar_job(jid, custo=custo(jid))
    return dict(ok=True)


_VOZES: dict = {}


def vozes() -> list:
    if not _VOZES.get("lista") or time.time() - _VOZES.get("t", 0) > 600:
        r = subprocess.run([PY, A3D, "conta", "vozes"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=dict(os.environ, PYTHONIOENCODING="utf-8"))
        out = []
        for l in r.stdout.splitlines():
            m = re.match(r"^([0-9a-f-]{36})\s+(.+?)\s{2,}(preset|element)\s", l)
            if m:
                out.append(dict(id=m.group(1), nome=m.group(2).strip(), tipo=m.group(3)))
        _VOZES.update(lista=out, t=time.time())
    return _VOZES["lista"]


def conta() -> dict:
    r = subprocess.run([PY, A3D, "conta", "status"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    m = re.search(r"—\s*(.+?) plan,\s*([\d.]+) credits", r.stdout)
    return dict(ok=bool(m), plano=m.group(1) if m else None, creditos=float(m.group(2)) if m else None,
                texto=r.stdout.strip()[:200], fila_edicao=FILA_EDICAO.qsize())


# ================================================================== HTTP
RAIZES = [PROJETOS.resolve(), SAIDA.resolve(), TRABALHO.resolve()]


class H(BaseHTTPRequestHandler):
    server_version = "EstudioA3D/1"

    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _corpo(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n).decode("utf-8") or "{}") if n else {}

    def _arquivo(self, f: Path):
        if not f.is_file():
            return self._json(dict(erro="não achei"), 404)
        tam = f.stat().st_size
        tipo = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        rng = self.headers.get("Range")
        ini, fim = 0, tam - 1
        if rng and rng.startswith("bytes="):
            a, _, b = rng[6:].partition("-")
            ini = int(a) if a else 0
            fim = int(b) if b else tam - 1
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {ini}-{fim}/{tam}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(fim - ini + 1))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        with open(f, "rb") as h:
            h.seek(ini)
            resto = fim - ini + 1
            try:
                while resto > 0:
                    pedaco = h.read(min(1 << 20, resto))
                    if not pedaco:
                        break
                    self.wfile.write(pedaco)
                    resto -= len(pedaco)
            except (ConnectionResetError, BrokenPipeError, ConnectionAbortedError):
                pass

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        try:
            if u.path in ("/", "/index.html"):
                return self._arquivo(WEB / "index.html")
            if u.path.startswith("/static/"):
                f = (WEB / u.path[len("/static/"):]).resolve()
                if WEB.resolve() not in f.parents:
                    return self._json(dict(erro="fora"), 403)
                return self._arquivo(f)
            if u.path == "/arquivo":
                f = Path(q.get("p", [""])[0]).resolve()
                if not any(r == f or r in f.parents for r in RAIZES):
                    return self._json(dict(erro="fora das pastas do estúdio"), 403)
                return self._arquivo(f)
            if u.path == "/api/jobs":
                return self._json(lista())
            if u.path.startswith("/api/job/"):
                return self._json(detalhe(u.path.split("/")[3]))
            if u.path == "/api/vozes":
                return self._json(vozes())
            if u.path == "/api/conta":
                return self._json(conta())
            return self._json(dict(erro="rota"), 404)
        except Exception as e:
            return self._json(dict(erro=str(e)), 500)

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        try:
            d = self._corpo()
            if u.path == "/api/novo":
                copys = d.get("copys") or [d]
                ids = []
                for c in copys:
                    if not (c.get("texto") or "").strip():
                        continue
                    ids.append(novo_job(c["texto"], c.get("titulo", ""), c.get("anexos") or [], bool(c.get("automatico"))))
                return self._json(dict(ok=True, ids=ids))
            m = re.match(r"^/api/job/([^/]+)/(acao|projeto)$", u.path)
            if m:
                jid, tipo = m.groups()
                return self._json(acao(jid, d) if tipo == "acao" else salvar_projeto(jid, d))
            return self._json(dict(erro="rota"), 404)
        except ValueError as e:
            return self._json(dict(erro=str(e)), 400)
        except Exception as e:
            return self._json(dict(erro=str(e)), 500)


def retomar():
    """ao reabrir o servidor: o que estava 'rodando' ficou orfao -> volta pra 'aguardando' com aviso."""
    for f in PROJETOS.glob("*/estudio.json"):
        try:
            J = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        mudou = False
        for e, v in J["etapas"].items():
            if v["status"] in ("rodando", "na_fila"):
                v["status"], v["nota"] = "aguardando", "interrompido (o estúdio foi fechado) — aprove de novo"
                mudou = True
        if J["status"] in ("rodando", "na_fila"):
            J["status"] = "aguardando"
            mudou = True
        if mudou:
            f.write_text(json.dumps(J, ensure_ascii=False, indent=1), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--porta", type=int, default=8765)
    a = ap.parse_args()
    retomar()
    threading.Thread(target=trabalhador_edicao, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", a.porta), H)
    print(f"Estúdio de Animação 3D aberto em http://localhost:{a.porta}  (Ctrl+C para fechar)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
