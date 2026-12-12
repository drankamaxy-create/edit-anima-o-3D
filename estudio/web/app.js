"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const ETAPAS = [["triagem", "Triagem"], ["imagens", "Imagens"], ["animacao", "Animação"], ["edicao", "Edição"]];
const ROT_STATUS = { pendente: "—", rodando: "rodando", aguardando: "esperando você", feito: "feito", erro: "erro", na_fila: "na fila" };

async function api(url, corpo) {
  const r = await fetch(url, corpo === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.erro || `erro ${r.status}`);
  return d;
}
function toast(msg, erro = false) {
  const t = $("#toast");
  t.textContent = msg; t.className = "toast ver" + (erro ? " erro" : "");
  clearTimeout(t._t); t._t = setTimeout(() => (t.className = "toast"), 3600);
}
const cr = (n) => (n == null ? "—" : n >= 100 ? Math.round(n).toLocaleString("pt-BR") : n.toLocaleString("pt-BR", { maximumFractionDigits: 2 }));

/* ============================================================ NOVA CRIACAO (varias copys) */
const copys = [];
let abaAtiva = 0;
function novaCopy() {
  const el = $("#tpl-editor").content.firstElementChild.cloneNode(true);
  const c = { el, anexos: [] };
  const ta = $("textarea", el), area = $(".area-colar", el), mini = $(".miniaturas", el), cont = $(".contador", el);
  const addArquivos = (files) => {
    [...files].filter((f) => f.type.startsWith("image/")).forEach((f) => {
      const rd = new FileReader();
      rd.onload = () => { c.anexos.push({ nome: f.name || `ref-${Date.now()}.png`, dados: rd.result }); desenhaMinis(); };
      rd.readAsDataURL(f);
    });
  };
  const desenhaMinis = () => {
    mini.innerHTML = c.anexos.map((a, i) => `<div class="mini"><img src="${a.dados}" alt=""><button data-i="${i}" title="tirar">✕</button></div>`).join("");
    $$("button", mini).forEach((b) => (b.onclick = () => { c.anexos.splice(+b.dataset.i, 1); desenhaMinis(); }));
  };
  ta.addEventListener("input", () => { cont.textContent = `${ta.value.length.toLocaleString("pt-BR")} caracteres`; desenhaAbas(); });
  ta.addEventListener("paste", (e) => { const f = [...(e.clipboardData?.files || [])]; if (f.length) { e.preventDefault(); addArquivos(f); } });
  $("input[type=file]", el).addEventListener("change", (e) => addArquivos(e.target.files));
  ["dragenter", "dragover"].forEach((t) => area.addEventListener(t, (e) => { e.preventDefault(); area.classList.add("arrastando"); }));
  ["dragleave", "drop"].forEach((t) => area.addEventListener(t, (e) => { e.preventDefault(); area.classList.remove("arrastando"); }));
  area.addEventListener("drop", (e) => addArquivos(e.dataTransfer.files));
  $(".titulo-copy", el).addEventListener("input", desenhaAbas);
  copys.push(c);
  $("#editores").appendChild(el);
  abaAtiva = copys.length - 1;
  desenhaAbas();
  ta.focus();
}
function desenhaAbas() {
  copys.forEach((c, i) => c.el.classList.toggle("ativo", i === abaAtiva));
  const abas = $("#abas");
  if (copys.length < 2) abas.innerHTML = "";
  else abas.innerHTML = copys.map((c, i) => {
    const nome = $(".titulo-copy", c.el).value.trim() || `Copy ${i + 1}`;
    const cheia = $("textarea", c.el).value.trim() ? "" : " (vazia)";
    return `<button class="aba ${i === abaAtiva ? "ativa" : ""}" data-i="${i}">${esc(nome)}${cheia}<span class="x" data-x="${i}">✕</span></button>`;
  }).join("");
  $$(".aba", abas).forEach((b) => (b.onclick = (e) => {
    if (e.target.dataset.x !== undefined) { const i = +e.target.dataset.x; copys[i].el.remove(); copys.splice(i, 1); abaAtiva = Math.max(0, Math.min(abaAtiva, copys.length - 1)); }
    else abaAtiva = +b.dataset.i;
    desenhaAbas();
  }));
  const n = copys.filter((c) => $("textarea", c.el).value.trim()).length;
  $("#criar-txt").textContent = n > 1 ? `Criar ${n} copys ao mesmo tempo` : "Criar";
}
$("#add-copy").onclick = novaCopy;
$("#criar").onclick = async () => {
  const lote = copys.map((c) => ({ texto: $("textarea", c.el).value, titulo: $(".titulo-copy", c.el).value.trim(), anexos: c.anexos, automatico: $("#auto").checked }))
    .filter((c) => c.texto.trim());
  if (!lote.length) return toast("Cole a copy primeiro.", true);
  const b = $("#criar"); b.disabled = true;
  try {
    const r = await api("/api/novo", { copys: lote });
    toast(r.ids.length > 1 ? `${r.ids.length} copys entrando na triagem ao mesmo tempo` : "Copy enviada — o Claude está separando fala e referências");
    copys.splice(0).forEach((c) => c.el.remove());
    novaCopy();
    await atualizaLista();
  } catch (e) { toast(e.message, true); } finally { b.disabled = false; }
};

/* ============================================================ LISTA */
let filtro = "todas", jobs = [];
$$("#filtros .chip").forEach((b) => (b.onclick = () => { filtro = b.dataset.f; $$("#filtros .chip").forEach((x) => x.classList.toggle("ativo", x === b)); desenhaLista(); }));
function seloDe(j) {
  if (j.status === "pronto") return ["pronto", "✓ pronto"];
  if (j.status === "erro") return ["erro", "erro"];
  if (j.status === "na_fila") return ["fila", "na fila de edição"];
  if (j.status === "rodando") { const e = ETAPAS.find(([k]) => j.etapas[k]?.status === "rodando"); return ["rodando", `${e ? e[1] : "rodando"}…`]; }
  if (j.status === "aguardando") return ["acao", "esperando você"];
  return ["", j.status];
}
function trilha(etapas) {
  return ETAPAS.map(([k, n]) => { const s = etapas[k]?.status || "pendente"; return `<div class="passo ${s}" title="${esc(etapas[k]?.nota || "")}"><div class="barra"><i></i></div><span>${n} · ${ROT_STATUS[s] || s}</span></div>`; }).join("");
}
function desenhaLista() {
  const vis = jobs.filter((j) => filtro === "todas" || (filtro === "acao" && j.status === "aguardando") ||
    (filtro === "rodando" && ["rodando", "na_fila"].includes(j.status)) || (filtro === "pronto" && j.status === "pronto"));
  $("#vazio").style.display = jobs.length ? "none" : "block";
  $("#grade").innerHTML = vis.map((j) => {
    const [cls, txt] = seloDe(j);
    return `<article class="cartao" data-id="${esc(j.id)}">
      <div class="capa">${j.capa ? `<img src="${j.capa}" alt="">` : `<div class="sem">🎭</div>`}
        <span class="selo ${cls}">${esc(txt)}</span>${j.criativos ? `<span class="nctv">${j.criativos} criativo${j.criativos > 1 ? "s" : ""}</span>` : ""}<button class="del" data-del="${esc(j.id)}" title="Excluir criação">✕</button></div>
      <div class="cartao-corpo"><h3>${esc(j.titulo)}</h3><div class="trilha">${trilha(j.etapas)}</div><div class="ultimo">${esc(j.ultimo)}</div></div>
    </article>`;
  }).join("");
  $$(".cartao").forEach((c) => (c.onclick = () => abre(c.dataset.id)));
  $$(".cartao .del").forEach((b) => (b.onclick = (ev) => { ev.stopPropagation(); exclui(b.dataset.del); }));
}
async function exclui(id) {
  if (!confirm("Excluir esta criação de verdade? (apaga a pasta do projeto)")) return;
  try { await api(`/api/job/${encodeURIComponent(id)}/acao`, { acao: "excluir" }); } catch (e) { }
  jobs = jobs.filter((j) => j.id !== id);
  if (aberto === id) fecha();
  desenhaLista();
}
async function atualizaLista() {
  try { const j = await api("/api/jobs"); const k = JSON.stringify(j); if (k !== ultimoJobs) { ultimoJobs = k; jobs = j; desenhaLista(); } } catch (e) { /* servidor fora */ }
}
let ultimoJobs = "";
async function atualizaConta() {
  try {
    const c = await api("/api/conta");
    $("#creditos").textContent = c.ok ? cr(c.creditos) : "sem login";
    $("#fila-n").textContent = c.fila_edicao;
    $("#pilula-fila").classList.toggle("ativa", c.fila_edicao > 0 || jobs.some((j) => j.etapas?.edicao?.status === "rodando"));
  } catch (e) {}
}

/* ============================================================ DETALHE */
let aberto = null, det = null, vozes = [], editando = false;
async function abre(id) {
  aberto = id; editando = false;
  $("#gaveta").classList.add("aberta"); $("#veu").classList.add("aberto"); $("#gaveta").setAttribute("aria-hidden", "false");
  $("#g-corpo").innerHTML = `<div class="chamada rodando"><div class="giro"></div><div class="tx"><b>Carregando…</b></div></div>`;
  if (!vozes.length) api("/api/vozes").then((v) => (vozes = v)).catch(() => {});
  await atualizaDetalhe(true);
}
function fecha() { aberto = null; $("#gaveta").classList.remove("aberta"); $("#veu").classList.remove("aberto"); $("#gaveta").setAttribute("aria-hidden", "true"); }
$("#fechar").onclick = fecha; $("#veu").onclick = fecha;
document.addEventListener("keydown", (e) => { if (e.key === "Escape") { if ($(".zoom")?.style.display === "grid") $(".zoom").style.display = "none"; else fecha(); } });

async function atualizaDetalhe(forcar = false) {
  if (!aberto) return;
  let d;
  try { d = await api(`/api/job/${encodeURIComponent(aberto)}`); } catch (e) { return; }
  const mudou = forcar || !det || det.atualizado !== d.atualizado || det.status !== d.status;
  det = d;
  $("#g-titulo").textContent = d.projeto?.titulo || d.titulo;
  $("#g-estado").textContent = seloDe(d)[1];
  $("#g-trilha").innerHTML = trilha(d.etapas);
  if (mudou && !editando) desenhaDetalhe(d);
  desenhaRegistro(d.log);
}

function chamada(d) {
  const e = d.etapas, c = d.custo || {};
  const soma = (...k) => k.reduce((a, x) => a + (c[x] || 0), 0);
  const rod = ETAPAS.find(([k]) => e[k]?.status === "rodando");
  if (rod) return `<div class="chamada rodando"><div class="giro"></div><div class="tx"><b>${rod[1]} em andamento</b><small>${esc(e[rod[0]].nota)}</small></div>
    <button class="botao perigo pequeno" data-acao="parar">Parar</button></div>`;
  if (e.edicao?.status === "na_fila") return `<div class="chamada rodando"><div class="ic">⏳</div><div class="tx"><b>Na fila de edição</b><small>${esc(e.edicao.nota)} · uma edição por vez para o render não travar o PC</small></div></div>`;
  const err = ETAPAS.find(([k]) => e[k]?.status === "erro");
  if (err) {
    const ac = { triagem: "triagem", imagens: "imagens", animacao: "animacao", edicao: "edicao" }[err[0]];
    return `<div class="chamada erro"><div class="ic">⚠️</div><div class="tx"><b>Deu erro na ${err[1].toLowerCase()}</b><small>${esc(e[err[0]].nota)} — o registro lá embaixo mostra o motivo.</small></div>
      <button class="botao fantasma" data-acao="${ac}">Tentar de novo</button></div>`;
  }
  if (e.imagens?.status === "aguardando") {
    const v = soma("personagens", "cenarios", "quadros");
    return `<div class="chamada"><div class="ic">🖼️</div><div class="tx"><b>Triagem pronta — confira e aprove as imagens</b>
      <small>Personagens, cenários e o quadro de cada cena. Ajuste descrições e vozes abaixo antes, se quiser. Saldo: ${cr(c.saldo)} créditos.</small></div>
      <button class="botao primario" data-acao="imagens">Aprovar imagens · ≈ ${cr(v)} créditos</button></div>`;
  }
  if (e.animacao?.status === "aguardando") {
    const v = soma("vozes", "videos");
    return `<div class="chamada"><div class="ic">🎞️</div><div class="tx"><b>Imagens prontas — aprove a animação</b>
      <small>Vozes travadas por personagem + vídeos Wan 3.0 480p + montagem dos criativos (mesmo corpo, gancho diferente). Refaça antes o que não ficou bom.</small></div>
      <button class="botao primario" data-acao="animacao">Aprovar animação · ≈ ${cr(v)} créditos</button></div>`;
  }
  if (e.edicao?.status === "aguardando") return `<div class="chamada"><div class="ic">✂️</div><div class="tx"><b>Criativos montados — mande editar</b>
      <small>Motor da Edição Premium sem b-roll: câmera, manchetes na zona segura, palavra atrás, sons, legenda, trilha e portão de qualidade. Não gasta crédito.</small></div>
      <button class="botao primario" data-acao="edicao">Editar os criativos</button></div>`;
  if (d.status === "pronto") return `<div class="chamada pronto"><div class="ic">🎉</div><div class="tx"><b>Pronto! Todos passaram no portão</b><small>${esc(d.entrega?.resumo || "")}</small></div></div>`;
  return "";
}

function desenhaDetalhe(d) {
  const P = d.projeto, T = d.triagem, E = d.entrega;
  let h = chamada(d);
  h += `<label class="interruptor" style="align-self:flex-start"><input type="checkbox" id="g-auto" ${d.automatico ? "checked" : ""}><span class="trilho"><span class="bolinha"></span></span><span>Automático <small>(segue sozinho até o fim)</small></span></label>`;

  if (E?.criativos?.length) {
    h += `<section class="secao"><h3>Criativos editados</h3><div class="players">${E.criativos.map((c) => `
      <div class="player"><div class="cab">${esc(c.nome)}<span class="badge ${c.portao === "PASSOU" ? "ok" : "no"}">${esc(c.portao || "?")}</span></div>
      ${c.url ? `<video src="${c.url}" controls preload="metadata" playsinline></video>` : "<small>arquivo não encontrado</small>"}
      <small>${c.duracao ? `${(+c.duracao).toFixed(1)} s · ` : ""}${esc(c.notas || "")}</small>
      ${c.folha_url ? `<a href="${c.folha_url}" target="_blank">folha de quadros do portão ↗</a>` : ""}</div>`).join("")}</div></section>`;
  }

  if (T) {
    const partes = ["gancho1", "gancho2", "gancho3", "corpo"].filter((k) => T.fala?.[k]);
    h += `<section class="secao"><h3>O que o Claude entendeu</h3>${T.resumo ? `<p style="margin:0;color:var(--txt2);line-height:1.5">${esc(T.resumo)}</p>` : ""}
      <div class="blocos-fala">${partes.map((k) => `<div class="fala"><span class="tag ${k}">${k.replace("gancho", "gancho ")}</span><p>${esc(T.fala[k])}</p></div>`).join("")}</div>
      <div class="notas">${[["Avisos", T.avisos], ["Referências usadas", T.referencias], ["Deixado de fora", T.ignorado], ["Decisões", T.decisoes], ["Dúvidas", T.duvidas]]
        .filter(([, l]) => l?.length).map(([t, l]) => `<div class="nota"><b>${t}</b><ul>${l.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>`).join("")}</div></section>`;
  }
  if (d.refs?.length) h += `<section class="secao"><h3>Imagens de referência</h3><div class="mini-acoes">${d.refs.map((r) => `<img src="${r.url}" style="height:90px;border-radius:10px;cursor:zoom-in" class="zoomavel" alt="">`).join("")}</div></section>`;

  if (P) {
    const vozOpts = (v) => `<option value="">— escolha a voz —</option>` + vozes.map((x) => `<option value="${x.id}|${x.tipo}" ${v?.voice_id === x.id ? "selected" : ""}>${esc(x.nome)} ${x.tipo === "element" ? "(sua clonada)" : ""}</option>`).join("");
    const podeRefazer = !["rodando", "na_fila"].includes(d.status) && d.etapas.imagens.status !== "pendente";
    h += `<section class="secao"><h3>Personagens</h3><div class="fichas">${Object.entries(P.personagens).map(([n, ch]) => `
      <div class="ficha" data-pers="${esc(n)}"><div class="img">${ch.url ? `<img src="${ch.url}" class="zoomavel" alt="">` : "ainda não gerado"}
        ${(ch.refs_url || []).filter(Boolean).length ? `<div class="refs">${ch.refs_url.filter(Boolean).map((u) => `<img src="${u}" alt="">`).join("")}</div>` : ""}</div>
        <div class="info"><div class="nome">${esc(n)}${ch.voz_travada ? `<span class="trava" title="A voz fica igual em todas as falas">🔒 voz travada</span>` : ""}</div>
        <textarea class="campo" data-k="descricao" rows="3">${esc(ch.descricao)}</textarea>
        <select class="campo" data-k="voz" ${ch.voz_travada ? "disabled" : ""}>${vozOpts(ch.voz)}</select>
        ${podeRefazer && ch.url ? `<button class="botao fantasma pequeno" data-refazer="personagens" data-alvo="${esc(n)}">↻ refazer imagem</button>` : ""}</div></div>`).join("")}</div></section>`;
    h += `<section class="secao"><h3>Cenários</h3><div class="fichas">${Object.entries(P.cenarios).map(([n, cn]) => `
      <div class="ficha cen" data-cen="${esc(n)}"><div class="img">${cn.url ? `<img src="${cn.url}" class="zoomavel" alt="">` : "ainda não gerado"}</div>
        <div class="info"><div class="nome">${esc(n)}</div><textarea class="campo" data-k="descricao" rows="3">${esc(cn.descricao)}</textarea>
        ${podeRefazer && cn.url ? `<button class="botao fantasma pequeno" data-refazer="cenarios" data-alvo="${esc(n)}">↻ refazer imagem</button>` : ""}</div></div>`).join("")}</div></section>`;

    const grupos = {};
    P.cenas.forEach((c) => (grupos[c.parte || "corpo"] ||= []).push(c));
    h += `<section class="secao"><h3>Cenas</h3><div class="cenas">${Object.entries(grupos).map(([parte, cs]) => cs.map((c) => `
      <div class="cena" data-n="${c.n}"><div class="q">${c.quadro_url ? `<img src="${c.quadro_url}" class="zoomavel" alt="">` : "sem quadro"}</div>
        <div class="meio"><div class="linha1"><span class="tag ${parte}" style="font-size:10.5px;font-weight:800;padding:3px 7px;border-radius:6px">${parte.replace("gancho", "gancho ")}</span>
          <span class="quem">${esc(c.personagem)}</span><span style="color:var(--txt3);font-size:12px">cena ${c.n}${c.voz_seg ? ` · ${(+c.voz_seg).toFixed(1)} s` : ""}</span></div>
          <div class="falatxt">“${esc(c.fala)}”</div>
          <div class="dupla"><textarea class="campo" data-k="acao" rows="2" placeholder="o que o personagem faz">${esc(c.acao)}</textarea>
            <textarea class="campo" data-k="camera" rows="2" placeholder="plano / câmera">${esc(c.camera || "")}</textarea></div>
          ${c.voz_url ? `<audio src="${c.voz_url}" controls preload="none"></audio>` : ""}
          <div class="mini-acoes">${podeRefazer && c.quadro_url ? `<button class="botao fantasma pequeno" data-refazer="quadros" data-alvo="${c.n}">↻ quadro</button>` : ""}
            ${podeRefazer && c.video_url ? `<button class="botao fantasma pequeno" data-refazervideo="${c.n}">↻ vídeo</button>` : ""}</div></div>
        <div class="lado">${c.video_url ? `<video src="${c.video_url}" controls preload="metadata" playsinline muted></video>` : ""}</div></div>`).join("")).join("")}</div>
      <div style="display:flex;gap:10px;align-items:center"><button class="botao fantasma" id="salvar">Salvar alterações</button><small style="color:var(--txt3)">mudou descrição, voz ou ação? salve antes de aprovar ou refazer</small></div></section>`;

    if (P.criativos && !E?.criativos?.length) {
      h += `<section class="secao"><h3>Criativos montados (antes da edição)</h3><div class="players">${Object.entries(P.criativos).map(([k, c]) => `
        <div class="player"><div class="cab">${esc(k)}<span class="badge ok">${(+c.duracao).toFixed(1)} s</span></div>${c.url ? `<video src="${c.url}" controls preload="metadata" playsinline></video>` : ""}
        <small>${esc(c.gancho).replace("gancho", "gancho ")} + corpo</small></div>`).join("")}</div></section>`;
    }
  }
  h += `<section class="secao"><details class="dobra" open><summary>Registro ao vivo</summary><div class="registro" id="registro"></div></details>
    <div style="display:flex;gap:8px"><button class="botao fantasma pequeno" data-acao="triagem" ${["rodando", "na_fila"].includes(d.status) ? "disabled" : ""}>↻ refazer a triagem</button></div></section>`;
  $("#g-corpo").innerHTML = h;
  ligaDetalhe();
}

function desenhaRegistro(linhas) {
  const r = $("#registro");
  if (!r) return;
  const noFim = r.scrollHeight - r.scrollTop - r.clientHeight < 40;
  r.innerHTML = (linhas || []).map((l) => `<div class="${l.tipo === "passo" ? "passo-l" : l.tipo}"><span class="t">${l.t}</span>${esc(l.msg)}</div>`).join("") || `<div class="saida">nada ainda</div>`;
  if (noFim) r.scrollTop = r.scrollHeight;
}

function ligaDetalhe() {
  const corpo = $("#g-corpo");
  $$("[data-acao]", corpo).forEach((b) => (b.onclick = () => acao({ acao: b.dataset.acao })));
  $$("[data-refazer]", corpo).forEach((b) => (b.onclick = () => acao({ acao: "refazer_imagem", cmd: b.dataset.refazer, alvo: b.dataset.alvo }, `Refazer ${b.dataset.refazer === "quadros" ? "o quadro" : "a imagem"} gasta ~1 crédito. Seguir?`)));
  $$("[data-refazervideo]", corpo).forEach((b) => (b.onclick = () => acao({ acao: "refazer_video", alvo: b.dataset.refazervideo }, "Refazer este vídeo no Wan 3.0 gasta créditos (≈0,75 por segundo). Seguir?")));
  $("#g-auto")?.addEventListener("change", (e) => acao({ acao: "automatico", valor: e.target.checked }));
  $$(".campo", corpo).forEach((c) => c.addEventListener("input", () => (editando = true)));
  $$(".zoomavel", corpo).forEach((i) => (i.onclick = () => { const z = $(".zoom") || criaZoom(); $("img", z).src = i.src; z.style.display = "grid"; }));
  const s = $("#salvar");
  if (s) s.onclick = salvar;
}
function criaZoom() { const z = document.createElement("div"); z.className = "zoom"; z.innerHTML = "<img alt=''>"; z.onclick = () => (z.style.display = "none"); document.body.appendChild(z); return z; }

async function salvar() {
  const mud = { personagens: {}, cenarios: {}, cenas: [] };
  $$("[data-pers]").forEach((f) => {
    const o = { descricao: $("[data-k=descricao]", f).value };
    const v = $("[data-k=voz]", f);
    if (v && !v.disabled && v.value) { const [id, tipo] = v.value.split("|"); o.voz = { voice_id: id, voice_type: tipo, variant: "elevenlabs" }; }
    mud.personagens[f.dataset.pers] = o;
  });
  $$("[data-cen]").forEach((f) => (mud.cenarios[f.dataset.cen] = { descricao: $("[data-k=descricao]", f).value }));
  $$(".cena").forEach((c) => mud.cenas.push({ n: +c.dataset.n, acao: $("[data-k=acao]", c).value, camera: $("[data-k=camera]", c).value }));
  try { await api(`/api/job/${encodeURIComponent(aberto)}/projeto`, mud); editando = false; toast("Alterações salvas"); atualizaDetalhe(true); }
  catch (e) { toast(e.message, true); }
}
async function acao(corpo, confirmar) {
  if (confirmar && !confirm(confirmar)) return;
  if (editando && ["imagens", "animacao", "refazer_imagem", "refazer_video"].includes(corpo.acao)) await salvar();
  try {
    await api(`/api/job/${encodeURIComponent(aberto)}/acao`, corpo);
    if (corpo.acao !== "automatico") toast({ imagens: "Gerando as imagens…", animacao: "Gerando vozes e vídeos…", edicao: "Entrou na fila de edição", triagem: "Refazendo a triagem…", parar: "Parado" }[corpo.acao] || "Feito");
    setTimeout(() => atualizaDetalhe(true), 600);
  } catch (e) { toast(e.message, true); }
}

/* ============================================================ ciclo */
novaCopy();
atualizaLista(); atualizaConta();
setInterval(atualizaLista, 3000);
setInterval(atualizaConta, 15000);
setInterval(() => atualizaDetalhe(), 2000);
