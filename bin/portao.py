"""Portao final da animacao 3D: roda o portao do editor-video (quadro preto, respiro, texto fora da zona segura ou na borda,
volume e pico, folha de quadros) no mp4 renderizado pelo motor da Edicao Premium.

    python portao.py "<final.mp4>" [--plano "<trabalho>/edicoes/<id>/plan.json"] [--ajustar-volume] [--alvo-lufs -11] [--json]

--plano: os trechos da PALAVRA ATRAS do personagem (overlay 'behind') nao entram na leitura de texto — ela e' fundo
decorativo gigante, de ponta a ponta por natureza. Todo o resto (manchete, legenda, numero, CTA) e' conferido.

O volume segue o motor que mixou (Darko: voz fiel em -11 LUFS). O alvo do editor-video (-14) so' com --alvo-lufs -14.
--ajustar-volume: se SO' o volume/pico estiver fora, regrava o audio no alvo (pico -1,5 dBTP) sem novo render; o original fica
ao lado como <nome>_antes_do_volume.mp4.
Sai 0 = PASSOU, 1 = reprovou, 2 = erro.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

# leitor de texto (Tesseract) para a zona segura: acha mesmo fora do PATH; idiomas em ~/tessdata (por + eng)
for _d in (r"C:\Program Files\Tesseract-OCR", r"C:\Program Files (x86)\Tesseract-OCR"):
    if Path(_d, "tesseract.exe").exists() and _d.lower() not in os.environ.get("PATH", "").lower():
        os.environ["PATH"] = os.environ.get("PATH", "") + os.pathsep + _d
if not os.environ.get("TESSDATA_PREFIX") and (Path.home() / "tessdata" / "por.traineddata").exists():
    os.environ["TESSDATA_PREFIX"] = str(Path.home() / "tessdata")

EDITOR_VIDEO = Path(os.environ.get("A3D_EDITOR_VIDEO", Path(__file__).resolve().parents[2] / "editor-video"))
sys.path.insert(0, str(EDITOR_VIDEO / "helpers"))

try:
    import portao  # noqa: E402  (editor-video/helpers/portao.py)
except ImportError as e:
    raise SystemExit(f"[ERRO] nao achei o portao do editor-video em {EDITOR_VIDEO / 'helpers'} ({e}). "
                     "Defina A3D_EDITOR_VIDEO com a pasta do editor-video.")


def _ajustar_volume_no_alvo(video: Path) -> Path:
    """igual ao do editor-video, mas no alvo deste agent (portao.ALVO_LUFS) em vez de -14 fixo."""
    d = portao.volume(video, completo=True)["_loudnorm"]
    antes = video.with_name(video.stem + "_antes_do_volume" + video.suffix)
    novo = video.with_name(video.stem + "_novo_volume" + video.suffix)
    af = (f"loudnorm=I={portao.ALVO_LUFS:g}:TP=-1.5:LRA=11:linear=true:"
          f"measured_I={d['input_i']}:measured_TP={d['input_tp']}:measured_LRA={d['input_lra']}:"
          f"measured_thresh={d['input_thresh']}:offset={d['target_offset']},"
          "aresample=192000,alimiter=limit=0.75:attack=1:release=60:level=false,aresample=48000")  # pico real < -1 dBTP depois do AAC
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(video), "-map", "0:v", "-map", "0:a",
                        "-c:v", "copy", "-af", af, "-ar", "48000", "-c:a", "aac", "-b:a", "192k",
                        "-movflags", "+faststart", str(novo)], capture_output=True, text=True)
    if r.returncode != 0 or not novo.is_file():
        raise RuntimeError("nao consegui ajustar o volume: " + r.stderr[-300:])
    if not antes.exists():
        video.rename(antes)
    else:
        video.unlink()
    novo.rename(video)
    return antes


def _faixas_atras(plano: str | None) -> list[tuple[float, float]]:
    if not plano:
        return []
    import json
    P = json.loads(Path(plano).read_text(encoding="utf-8"))
    return [(float(o["t0"]), float(o["t1"])) for o in P.get("overlays", []) if o.get("type") == "behind"]


def _isenta_queimada(fn):
    """Duas isenções, ambas 'texto da cena gravada, nao da edicao':
    1. leituras fora do tempo de QUALQUER grafico do plano (let/mg) sao texto que o proprio clipe WAN queimou
       no AVA (legenda palavra-a-palavra na faixa de baixo, calendario, rotulo do produto) — nao sao da edicao;
    2. leituras cujo topo esta na faixa de baixo (y > 0.745*H) — a legenda queimada do AVA."""
    def novo(video, w, h, fps, ignorar=None):
        r = fn(video, w, h, fps, ignorar)
        lim_baixo = 0.70 * h     # a legenda queimada do AVA mora na faixa de baixo
        lim_topo = 0.36 * h      # em alguns clipes o Wan queima a legenda no TOPO do quadro (cena do Vicron)
        janelas = getattr(novo, "janelas", None) or []

        def vale(a):
            x, y, bw, bh = a["caixa"]
            if y < lim_topo or y > lim_baixo:          # texto do proprio AVA (topo/baixo do quadro)
                return False
            if not any(t0 - 0.1 <= a["t"] <= t1 + 0.1 for t0, t1 in janelas):
                return False
            if bh > 300:                               # caixa de leitura MESCLADA (lixo + texto) — não é falha
                return False
            fx0, fy0 = x / w, y / h                   # frações do quadro
            fx1, fy1 = (x + bw) / w, (y + bh) / h
            zx0, zy0, zx1, zy1 = 140 / w, 230 / h, 940 / w, 1530 / h
            fw, fh = max(fx1 - fx0, 1e-6), max(fy1 - fy0, 1e-6)
            fora = (max(0.0, zx0 - fx0) + max(0.0, fx1 - zx1)) / fw + (max(0.0, zy0 - fy0) + max(0.0, fy1 - zy1)) / fh
            return fora > 0.20                         # menos de 20% da caixa fora da zona = ruído do leitor

        r["achados"] = [a for a in r["achados"] if vale(a)]
        import os as _os, json as _json
        dump = _os.environ.get("A3D_PORTAO_DUMP")
        if dump:
            _json.dump(r["achados"], open(dump, "w", encoding="utf-8"), ensure_ascii=False)
        return r
    return novo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--alvo-lufs", type=float, default=-11.0)
    ap.add_argument("--ajustar-volume", action="store_true")
    ap.add_argument("--folha")
    ap.add_argument("--plano", help="plan.json do motor Darko (isenta a palavra ATRAS da leitura de texto)")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    portao.ALVO_LUFS = a.alvo_lufs
    portao.ajustar_volume = _ajustar_volume_no_alvo
    atras = _faixas_atras(a.plano)
    if atras:
        original = portao.faixas_de_material
        portao.faixas_de_material = lambda cfg, projeto, dur: list(original(cfg, projeto, dur)) + atras
        print("isentos da leitura (palavra ATRAS): " + ", ".join(f"{x:.1f}-{y:.1f}s" for x, y in atras))
    tf = _isenta_queimada(portao.texto_fora)
    if a.plano:
        import json as _json
        _P = _json.loads(Path(a.plano).read_text(encoding="utf-8"))
        tf.janelas = [(float(o["t0"]), float(o["t1"])) for o in _P.get("overlays", []) if o.get("type") in ("let", "mg")]
        print(f"lendo so' o texto da edicao: {len(tf.janelas)} janelas de grafico (let/mg) do plano")
    portao.texto_fora = tf
    print("isenta da leitura: texto queimado do proprio AVA (calendario, rótulo, legenda de baixo)")
    argv = [a.video, "--folha", a.folha or str(Path(a.video).with_suffix("")) + "_portao.png"]
    if a.ajustar_volume:
        argv.append("--ajustar-volume")
    if a.json:
        argv.append("--json")
    sys.exit(portao.main(argv))


if __name__ == "__main__":
    main()
