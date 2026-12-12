"""PLANO DE EDICAO DA ANIMACAO 3D — UM arquivo para os 3 criativos (motor da Edicao Premium, SEM B-ROLL).
Copie para <trabalho>/edicoes/<BASE>_plano.py, reescreva pela fala e rode UMA vez por criativo:

    "<python do pacote>" <BASE>_plano.py 1      -> edicao do criativo C1 (gancho 1 + corpo)
    "<python do pacote>" <BASE>_plano.py 2
    "<python do pacote>" <BASE>_plano.py 3

Cada um grava o plan.json em <trabalho>/edicoes/<BASE>_c<k>/ SO' se passar nos portoes. Depois renderize cada um:
    "<python do pacote>" "<raiz>/motor/lote/renderizar.py" <BASE>_c<k> "<nome> - C<k>" --jobs 2

REGRA: o CORPO e' editado UMA vez (funcao corpo) e entra IGUAL nos 3 — mesma identidade visual, mesmas manchetes, mesma camera,
mesmos sons, nos mesmos pontos da fala (as ancoras T("...") acham a palavra no criativo certo sozinhas). So' o GANCHO muda.
Nada de b-roll: nada de L.b, MGC, split. Projeto sem ganchos: rode sem numero (criativo unico, id = BASE).
"""
from lote import *  # noqa  (Editor, Lote, KIN, FOCO, ATRAS, fecha, novo_editor, PACK, MUS, SFXD)
import io
import json
import sys

BASE = "<base>"                                     # id curto, sem espaco
PROJ = r"<pasta do projeto de animacao>"
VEL = 1.0                                           # animacao: 1.0 (ate' 1.05 se pedirem mais ritmo)
NOME = "<Nome da identidade>"                       # a MESMA identidade visual nos 3 criativos

K = int(sys.argv[1]) if len(sys.argv) > 1 else 0
ID = f"{BASE}_c{K}" if K else BASE
PASTA = f"{PROJ}/criativos/C{K}" if K else PROJ
INFO = json.load(io.open(f"{PASTA}/cenas_no_ava.json", encoding="utf-8"))
CENAS = INFO["cenas"] if isinstance(INFO, dict) else INFO
CORPO_T0 = (INFO.get("corpo_t0") if isinstance(INFO, dict) else 0.0) or 0.0

E = novo_editor(ID, f"{PASTA}/AVA.mp4", VEL, identidade=BASE, nome=NOME, tom=None)
L = Lote(E, ID, {}, fonte="pasta")                  # SEM B-ROLL: catalogo vazio e L.b() NUNCA e' chamado
T = E.T
S = lambda p, after=0.0, d=0.04: T(p, after=after) - d   # noqa: E731  ancora 40 ms antes da palavra
TC = CORPO_T0 / VEL                                  # onde o corpo comeca NESTE criativo
CORTES = [c["t0"] / VEL for c in CENAS[1:]]          # trocas de cena (gancho->corpo incluida)
# ZONA SEGURA (editor-video: texto em x 140-940, y 230-1530): manchete CENTRALIZADA, no maximo 780 px de largura, abaixo de y 230.
# Use SEMPRE  KIN(..., **ZS)  — sem isso a manchete do motor encosta a 92 px da borda e o portao reprova.
ZS = dict(kin={"layout": "centro"}, maxw=780, y=0.16)
# Personagem 3D em CLOSE (o detector de rosto do motor NAO ve rosto 3D): manchete do GANCHO vai no PEITO (ZG, a legenda some
# no gancho) e numero/contador em y 0,53 (entre a boca e a legenda). Em y 0,16 cobria os olhos e o portao reprovou (vovo, 11/12).
ZG = dict(ZS, y=0.62)


# ================================================================== GANCHOS (um por criativo; o quadro 1 ja' chama)
def gancho1():
    t1 = T("<palavra do fim do gancho 1>")
    KIN(E, 0.0, t1 - 0.06, ["<LINHA 1>", "<LINHA 2>"], destaque=["<PALAVRA>"], size=105, **ZG)
    E.sfx_at("hit", 0.02, "onset", -14)


def gancho2():
    t1 = T("<palavra do fim do gancho 2>")
    KIN(E, 0.0, t1 - 0.06, ["<LINHA 1>", "<LINHA 2>"], destaque=["<PALAVRA>"], size=105, **ZG)
    E.sfx_at("hit", 0.02, "onset", -14)


def gancho3():
    t1 = T("<palavra do fim do gancho 3>")
    KIN(E, 0.0, t1 - 0.06, ["<LINHA 1>", "<LINHA 2>"], destaque=["<PALAVRA>"], size=105, **ZG)
    E.sfx_at("hit", 0.02, "onset", -14)


# ================================================================== CORPO (IGUAL nos 3 — ancore SEMPRE pela palavra, nunca por segundo)
def corpo():
    # SEM palavra ATRAS do personagem (regra do dono 12/12: o recorte quadro a quadro pesa demais) -> use KIN
    # numero falado -> contador | lista -> manchete palavra por palavra | pergunta -> caixinha | chamada -> seta
    # E.mg("numero", T("<10>") - 0.05, S("<proxima>"), consume=False, ate=10, sufixo="+ ANOS", label="...", y=0.075, size=170)
    # KIN(E, T("<a>") - 0.05, S("<proxima>"), ["<A>", "<B>", "<C>"], frase="<a, b e c>", destaque=["<C>"], size=125, foco=True, **ZS)
    # E.esconde_legenda("<mesmo texto da manchete>")
    # tz = T("<clica>")
    # E.mg("seta", tz - 0.05, E.total + 0.5, consume=True, linhas=["<CLIQUE NO LINK>", "<apoio>"], y=0.70, y_alvo=0.92, size=100)
    pass


{1: gancho1, 2: gancho2, 3: gancho3}.get(K, gancho1)()
corpo()

# ------------------------------------------------------------------ CAMERA + som de troca de cena (igual nos 3, relativo aos cortes)
E.auto_camera(levels=(1.0, 1.05, 1.01, 1.06, 1.02, 1.05), snaps=[(t + 0.02, 0.04) for t in CORTES], drift=0.015)
for t in CORTES:
    E.sfx_at("whoosh", t - 0.08, "peak", -24)

# ------------------------------------------------------------------ TRILHA (a mesma nos 3; a virada fica no CORPO)
music = [dict(file=PACK + "Lyrical Piano/Lyrical Piano Advertising Background 2.mp3", t0=0.0, t1=E.total, gain_db=-31, duck_db=6,
              xf=1.4, fade_out=1.4)]

fecha(E, L, music,
      hl=["<palavras de destaque na legenda>"],
      danger=[],
      trans=("zoomin",))
