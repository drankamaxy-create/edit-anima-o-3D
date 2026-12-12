# MEMORIA da conversa (Drael)

> Eu atualizo este arquivo a cada passo relevante. Quando o contexto estiver acabando: SALVO aqui e releio para continuar de onde parou. Ultima atualizacao: 11/12/2026 08:05 UTC.

## Projeto
- "Estudio de Animacao 3D" em `animacao-3d/estudio/`: site local (servidor.py, http://localhost:8765, atalho ABRIR ESTUDIO.bat). Copiar → triagem → imagens → animacao → edicao (fila unica).
- Este terminal abriu em `animacao-3d/estudio/` — as ferramentas de arquivo so alcancam de la pra dentro; pra mexer no resto, `/cd E:\backup edit oraculo\EDIT ANIMAÇÃO 3D` ou usar run+node.

## Feito nesta conversa (11/12)
- Motor de edicao/triagem trocado de Claude Code para DRAEL, a pedido do dono.
  - `servidor.py`: `claude()` → `agent()` chamando `drael.exe drael.js -p --output-format stream --mode bypass`; prompt entra por stdin.
  - PEGADINHA: `Drael/node/drael.exe` e o NODE PURO (da `bad option`); o CLI e o `drael.js` ao lado. `_acha_drael()` retorna `[exe, js]`; sem .cmd.
  - Parser do stream do Drael: eventos `init/text/tool/result/end`; texto vem picotado → acumulo e despejo no log (tipo `agent`); ferramentas com tipo `ferramenta`; erro se `stopped` != end_turn ou `refused`.
  - Front: "Claude" → "Drael" em app.js/index.html; CSS `.registro .claude` → `.registro .agent`.
  - Anotado no `DIARIO.md` (bloco Estudio).
- Teste de fumaca ponta a ponta do `agent()`: rc 0, ferramenta e texto no log do card. Pasta de teste apagada.
- Servidor reiniciado com o codigo novo e no ar (porta 8765).

## Produto como referencia (11/12, 2a metade)
- Dono tem FOTO DO PRODUTO e reclamou que o produto sai generico. Cabos ligados:
- `bin/a3d.py` `job_quadro()`: `referencias` da cena (`_refs()`, ate 4 imagens) agora entram no `image=[...]` do quadro + frase no prompt (produto IGUAL ao da foto, nunca inventado).
- `prompt_triagem` (servidor.py): bullet PRODUTO — foto do produto vai em `referencias` de CADA cena em que aparece; descrever no `estilo_visual`.
- `SKILL.md` (fonte) + reinstalado em `~/.claude/skills/animacao-3d/` via `instalar.py`.
- Fluxo pro dono: criacao nova = botao "referencias`/anexar no editor do site; projeto ja criado = soltar a foto em `PROJETOS/<id>/referencias/` e clicar "triagem" (refazer).
- Projeto vivo de teste: `PROJETOS/1211-034026-ideia` ("Linha de Baixo", suplemento Vicron) — triagem ja rodou comigo pelo site; `referencias/` vazio; esperANDo a foto do produto + refazer triagem.
- cmd.exe: `<`/`>` dentro do `node -e` viram redirect → usar `\u003c\u003e`; `%` literal ok; backslash duplica em `-e` (usar charCode quando duvidar).

## Regra: fala sempre em PT-BR (11/12)
- Dono: "as copy e pra ser faladas todas em portugues, essa IA gera em ingles → regra".
- Regra gravada em `SKILL.md` (PASSO 1, "Idioma da fala") e no `prompt_triagem`: fala SEMPRE pt-BR palavra por palavra, nunca traduzir; ingles so pros campos internos; voz sempre brasileira.
- SKILL.md reinstalado (`instalar.py`). Servidor reiniciado.
- Voz do projeto "Linha de Baixo" = Marcus (preset 6f98...). Teste de 1 linha em PT gerado em `PROJETOS/1211-034026-ideia/teste-voz/marcus-ptbr-teste.mp3` e aberto pro dono ouvir; se soar gringa, trocar a voz do NARRADOR.
- DONO disse "troca" → NARRADOR do "Linha de Baixo" trocado p/ ANDRE (preset f1e8226e-2248-4d5f-b43c-0a79e9949dbf). Testes abertos p/ ele ouvir: `teste-voz/andre.mp3`, `ines.mp3`, `marcus-ptbr-teste.mp3`. Se ele preferir outra, trocar de novo (sem custo: `vozes` ainda nao rodou).


## Voz por genero + voz nativa do Wan + botao excluir (11/12)
- Dono: voz = CLONE (`element`) do genero certo; identificar na copy se narra homem ou mulher. Personagem 3D sem rosto → voz NATIVA do Wan (`voz: null` + `voz_descricao`, consistencia pela descricao igual em todas as cenas).
- `a3d.py`: `job_video()` sem voz manda `generate_audio=True` + `voz_descricao` no prompt; `seg_video()` estima a fala (~11 chars/s) quando nao ha audio; `cmd_vozes` pula quem tem `voz: null`. `montar` ja tolerava.
- `prompt_triagem` + `SKILL.md` (reinstalado): mesma regra. Site: botao ✕ de EXCLUIR no card (acao "excluir` no servidor = mata processos + `rmtree` da pasta).
- Projeto "Linha de Baixo": NARRADOR agora `voz: null` + `voz_descricao` (masc. BR calmo/curioso). Cenarios INTERIOR_CORPO/PRODUTO_CTA tinham falhado NSFW → descricoes suavizadas ("torso", "clean diagram/product photo").
- RESOLVIDO: "ele fica piscando` = o card do site → tirei a animacao "respira` da barra ambar de "esperando voce` (`.passo.aguardando .barra i` agora e estatica; o ambar continua la pra marcar).


## Cards pulsando de novo (resolvido)
- "os cards prontos ainda ficam pulsando": o setInterval(3s) redesenhava a grade inteira e a animacao `entra` dos `.cartao` repetia. Correcao: `atualizaLista` so redesenha quando o JSON dos jobs muda (`ultimoJobs`) + animacao `entra` removida do `.cartao`.

## Imagens nao seguiam a foto do produto + erros (11/12)
- Dono mandou a FOTO DA CAIXA VICRON em 4 copys novas (b604/b608/b609/b611); imagens saiam com a caixa INVENTADA.
- CAUSA 1 (corrida): `personagens` e `cenarios` rodam em processos paralelos e cada um gravava o projeto.json INTEIRO → o segundo apagava o `imagem` do primeiro e `quadros` dizia "falta a imagem". Correcao: recarregar o projeto na HORA de salvar e gravar so a propria secao.
- CAUSA 2: gpt_image barrava o esqueleto raio-x como "nsfw" (intermitente) → `job_personagem` acrescenta "Clean anatomical-diagram look, translucent, no skin, family-friendly" quando a descricao e x-ray/anatomic/skeleton.
- Foto do produto LIGADA nos 4 projetos: `referencias` do cenario de produto (ENCERRAMENTO/MACRO_PRODUTO/DIORAMA+VITRINE; b604 nas cenas 10/12/13) + prompt_triagem e SKILL.md mandam ligar no cenario E nas cenas.
- b609 status corrigido rodando→aguardando. SKILL.md reinstalado.


## Automacao quebrada na voz nativa + 4 copys devolvidas as imagens (11/12)
- Dono: "por que a automacao de ir direto sem pedir permissao nao funciona?". CAUSA: com `voz: null` (regra nova), `vozes` skipava e `cmd_videos` exigia arquivo de voz em toda cena com fala → "cena 1 sem voz" matava a esteira (b609 parou ai; as outras 3 nem chegaram). Correcao: `tem_voz` no `cmd_videos` (so exige voz/voz_do quando o personagem tem voz ElevenLabs).
- Efeito colateral da corrida antiga: o campo `imagem` do personagem do b604 foi apagado pelo processo do cenarios → ele regera o esqueleto (agora com o prompt anti-NSFW).
- Itens de produto zerados (`imagem/quadro = null`) nos 4 projetos e `acao imagens` disparada nos 4 → regerando com a foto da caixa ligada; automatico=true entao a esteira segue sozinha imagens→animacao→edicao.


## Maratona da edição b604 + AVAs silenciosos (11/12)
- Dono: "ta demorando muito, ta travada ou algo repetindo?". DIAGNÓSTICO: não travada — 6 rodadas de render (05:32→10:25), cada uma com causa diferente: AVA silencioso (bug `anullsrc` no montar com voz null, corrigido às 09:33 pela própria sessão de edição), silêncio de até 4 s nos clipes Wan (decup), typo "DEMOORA", colisão de KIN, piscada pós-decup, mattes velhos.
- Ação: b608/b609 tinham AVA silencioso (-91 dB) → `a3d montar` re-rodado (background). b611 tem voz clonada (AVA ok). Licao no DIARIO.md.
- b604 ainda rodando (rodada final: mattes+piscada do C1/C3). Fila: b611? b608, b609 esperam.


## Assumi a edição do b604 (11/12, ~13:45)
- Dono: "tá travado, quase 12 h". MATOU o loop: a sessão de edição (17092, 9 h) repetia o mesmo par de PISCADAS — (a) par de cortes da fonte a 0,1 s (26,0/26,1 etc.) e (b) snap de câmera em corte+0,02 (degrau de zoom colado no corte). O "congela extra" que ela punha não cobria nenhum dos dois.
- MATOU a sessão (taskkill 17092/T) e corrigiu o plano direto em `trabalho/edicoes/1211040020vidh_plano.py`: snaps dos cortes vão para t+0,25 (fora da janela de 0,12 s do piscadas.py) + congela ±0,05 s em todo par de cortes_T com gap <0,15 s.
- Corrente solta (pid 28704, log `.drael/runs/31644-2.log`): para k in 1..3 → plano K → renderizar cK --jobs 2 → portao --plano --ajustar-volume. Quando acabar: escrever entrega.json + etapa edicao feito/status pronto (o worker do servidor já tinha marcado erro quando matei a sessão).


## Colisão edicoes/1211040020vidh_cK (descoberta ~14:05)
- TODOS os 4 projetos Vicron compartilham o BASE "1211040020vidh" → a edição do b611 (sessão viva, pid 21084, desde 13:37) escria em `edicoes/1211040020vidh_cK` + `1211040020vidh_plano.py` os mesmos arquivos que a cadeia do b604. Por isso o plano do b604 começou a ler words do b611 ("Um homem depois dos quarenta...") e o KeyErro 'cafezinho'.
- Separação: b611 fica com `vidh_cK`; b604 ganha namespace próprio `edicoes/1211040020vidh604_cK` + `1211040020vidh604_plano.py` (plano b604 = c1/plan_c1.py A+v2 com BASE trocado). Cadeia pid 14448 (`.drael/runs/31644-5.log`): preparar (ASR) → plano → renderizar → portao, k=1..3.
- Lição pro DIARIO: antes de montar cadeia de edição, conferir se outro projeto não usa o mesmo id de edicoes (BASE por projeto, não por cliente).


## Estado atual / pendencias
- Nada pendente do pedido. Proximo passo natural: o dono colar uma copy no site e a triagem/edicao rodarem comigo de verdade.
- Referencias a `~/.claude/skills/animacao-3d/SKILL.md` nos prompts ficaram de proposito (caminho real do arquivo; Drael le pelo run).
- Maquina: Windows, venv em `F:/JACK AUTO EDIT/SKILLS DARKO AUTO EDIT/2 - EDICAO PREMIUM/.venv` (python do servidor).
## Motor de volta pro Claude Code (12/12 01:31)
- Drael recusa (plano semanal sem API). `ESTUDIO_MOTOR` padrao `claude`. base_edicao unico (b604=1211040020vidh604, b611=1211040020vidh fixados no estudio.json; b608/b609 calculados).
- 4 projetos postos na fila de edicao pelo site: b604 → b611 → b608 → b609 (uma por vez).
- 01:41 sem ATRAS/recorte (regra + bug do "behind" no renderizar.py corrigido). Fila refeita: b604 rodando → b611 → b608 → b609.
