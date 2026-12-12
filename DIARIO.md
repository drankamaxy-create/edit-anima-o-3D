# DIÁRIO do agent animacao-3d

> Cada correção da pessoa ou bug achado: data · o que ela disse · o que mudou · onde. A regra em si vai para o SKILL.md.

## Decisões de origem (11/12/2026)
- Criação só pela CLI do Higgsfield, login próprio do agent em `.higgsfield/` (variáveis `HIGGSFIELD_CREDENTIALS_PATH` e
  `HIGGSFIELD_CONFIG_PATH`), separado do login global usado pelos outros agents.
- Fala: `text2speech_v2` (variant elevenlabs, vozes `preset` ou `element` clonadas).
- ~~intone / seedance~~ → substituídos pela regra do dono de 11/12 (Wan 3.0 480p, ver Registro).
- Imagens (personagem, cenário, 1º quadro): `gpt_image_2_6`.
- Edição: motor da Edição Premium (Darko) com `Lote` de catálogo vazio → 0% b-roll; passou nos portões do `revisar()` no teste.
- Conferência final: portão do editor-video com alvo de volume do Darko (−11 LUFS).
- Preços vistos: imagem ~0,75 crédito · voz ~0,15 · Seedance 8 s 1080p = 128.

## Prompts aprovados
(vazio — anote aqui personagem/cena que a pessoa aprovou, com o prompt)

## Registro
- 11/12 · teste de ponta a ponta · portão reprovou 6 respiros (pausas da voz entre frases) e pico −0,9 dBTP · pausas da voz agora encurtadas para 0,12 s no `limpa_voz` ANTES de animar; `bin/portao.py --ajustar-volume` corrige volume/pico no alvo −11.
- 11/12 · teste 2 · `silenceremove` deixava passar a 1ª pausa da fala (0,30 s) → `limpa_voz` agora corta pela medição (`silencedetect` −40 dB) e emenda com 0,12 s; pico estourava depois do ajuste de volume → limitador no `portao.py`. Resultado: PASSOU (−11,7 LUFS, pico −2,4 dBTP, 0 respiro).
- 11/12 · teste 2 · a manchete do motor (estilo `assinatura`) encostou à esquerda FORA da zona segura (x < 140) e o portão não leu texto (sem Tesseract nesta máquina) → olhar SEMPRE a folha `_portao.png`; manchete fora da zona = trocar `size`/linhas mais curtas.
- 11/12 · motor Darko reprova > 11 letreiros/MG por minuto: em animação curta (15 s) cabem 2.
- 11/12 · Tesseract 5.4 instalado (winget) + português em `~/tessdata` (com `configs/`, sem ela o modo tsv não devolve posição e o portão lê nada) · o portão agora REPROVA texto fora da zona segura sozinho (pegou "do cerebro" do teste em x≈90).
- 11/12 · dono: "sempre usar pro vídeo wan 3.0 em 480p 9:16; constância nas vozes; copy com 3 ganchos e 1 corpo → 3 criativos com o mesmo corpo; imagens qualquer motor desde que fiquem boas" · `a3d.py`: `modelo_video()` = wan3_0, `resolucao` 480p, quadro de TODA cena vira `image_references` + voz como `audio_references` (o Wan não aceita start_image junto com áudio de referência); `voz_travada` por personagem + `vozes --trocar-voz`; roteiro com `[GANCHO k]`/`[CORPO]`; `montar` gera `criativos/C1..C3`; plano único `plan_animacao.py` com `gancho1..3()` + `corpo()` e `identidade=BASE` · Wan 3.0 480p = 0,75 crédito/s (5 s = 3,75); 3 criativos de ~15 s ≈ 24 créditos no total.

## 2026-12-11 · Estúdio (site local)
- C2 refeito com manchetes na zona segura (ZS) + isenção do ATRAS no portão: PASSOU (-11.7 LUFS, pico -2.3, sem texto fora da zona).
- Site em estudio/servidor.py (http://localhost:8765, atalho ABRIR ESTUDIO.bat). Triagem = Claude em 2º plano separa fala x referência do texto bagunçado; imagens e animação gastam crédito só no botão Aprovar; edição em fila única.
- Windows: o claude.cmd corta argumento com quebra de linha e perde as flags seguintes → o prompt vai pela entrada (stdin) e uso o claude.exe nativo.
- a3d.py aceita `referencias` (imagens que a pessoa manda) em personagem/cenário → entram como --image.
- Pedido do dono: gerar tudo de uma vez. a3d.py dispara personagens/cenários/quadros/vídeos em paralelo (A3D_PARALELO, padrão 8; um erro não derruba os outros). No site, personagens e cenários rodam juntos e depois todos os quadros.
- 11/12 · vovó do chá · personagem 3D em CLOSE: manchete em y 0,16 cobre olhos (o detector de rosto do motor não vê o 3D) e número em y 0,075 sai da zona → manchete do gancho em y 0,62 (peito; legenda some no gancho), número em y 0,53; prévia de quadros com `engine/render.py plan.json f0 f1 out.mp4` antes do render; `ancoras.py` exige `plan_<id>.py` em cada pasta (copiar o plano único); salto de 2 quadros no clipe Wan só foi meio congelado → `congela` extra no plan.json pelo plano.
- 11/12 · voz nativa do Wan (voz: null) — licções da maratona de edição do "O Ladrao Doce" (5h30, 6 rodadas de render): (1) `_normaliza_cena` usava `anullsrc` quando voz null → AVA SILENCIOSO (corrigido; AVAs de b608/b609 re-montados); (2) clipe do Wan tem até ~4 s de silêncio no início/fim → usar `--decup agressiva` no prep e esperar mattes/âncoras velhas depois do decup; (3) cada conserto do portão = re-render de 12-25 min por criativo → conferir prévia de quadro ANTES do render inteiro sempre.
- 11/12 · dono: "mude o motor de edição do Claude para o Drael" → `estudio/servidor.py` agora roda `drael.exe -p --output-format stream --mode bypass` (`node/drael.exe` é o Node puro; o servidor chama `drael.exe drael.js` direto — sem .cmd, testado e ok); parser dos eventos do stream do Drael (init/text/tool/result/end, texto acumulado); tipos de log "claude"→"agent"; textos do site trocados.

## 11/12 — edicao do b604 (Ladrao Doce)
- **Um id de edicoes por PROJETO, nao por cliente.** Os 4 projetos Vicron compartilham BASE "1211040020vidh" → edicoes/1211040020vidh_cK era UM so: a edicao do b611 sobrescrevia words/plan/plano.json da cadeia do b604 no meio do jogo (KeyError 'cafezinho' = plano do b604 lendo ASR do b611). Separei com `1211040020vidh604_cK` + `1211040020vidh604_plano.py`. Antes de montar cadeia de edicao: conferir quem mais usa a pasta.
- **PISCADA de par de cortes**: dois cortes da fonte a 0,1 s (emenda da decupagem colada num corte da fonte) nunca passam no _limpo do piscadas.py (eventos tem que cair no MESMO quadro). Correcao que funcionou: fechar a lacuna da decupagem <0,15 s no meio (keep) = uma tomada continua = um corte limpo; e tirar o snap de camera por corte (degrau de zoom colado no corte = PISCADA). O "congela extra" nao resolvia nenhum dos dois.
- **revise reprova texto duplicado legenda x grafico**: a tarja "...VOCE PAGA SO O FRETE" viva ate' +0,1" do tempo da palavra "frete" colidia com a legenda dizendo "frete". Correcao: tarja morre em S(palavra) - 0,5.

- 12/12 · Drael recusou tudo ("a semana nao inclui" API/editor) → dono: "volta pro Claude Code". `servidor.py`: `agent()` despacha por `ESTUDIO_MOTOR` (padrao `claude`; `drael` continua disponivel); `_agent_claude` = `claude.exe -p --output-format stream-json --verbose --permission-mode bypassPermissions`, prompt por stdin, sem CLAUDECODE/CLAUDE_CODE_* no env. Id base da edicao agora UNICO por projeto (`base_edicao()`: 10 chars + hash; `estudio.json.base_edicao` fixa) — jid[:14] colidia em copys do mesmo lote.
- 12/12 · dono: "remove o recorte do personagem" → `ATRAS` PROIBIDO (SKILL.md reinstalado, modelos/plan_animacao.py, prompt_edicao). BUG no motor Darko: `renderizar.py` rodava o matte se a string `"behind"` aparecesse no plan.json — e ela SEMPRE aparece (chave de estilo da identidade) → recortava em todo render. Agora so' se houver overlay `type == "behind"` (backup renderizar.py.bak_20261212). b604: 2 ATRAS trocados por KIN (backup *_plano.antes_sem_atras.py).
- 12/12 · b604 Ladrao Doce · o Wan 3.0 QUEIMA legenda falsa no clipe (texto inventado tipo "A so gam fogo das veias", faixa y~1390-1650) em cenas de prompt com "on-screen text"/captions no estilo_visual → antes de editar, olhar a faixa de baixo do AVA (1 quadro/s) e, se tiver, desfocar a faixa SO' nessas cenas no ava_exposto.mp4 (mesmos quadros/audio; script `PROJETOS/<id>/_limpa_legenda_wan.py`); na criação, tirar "captions/on-screen text" do estilo_visual/acao.
