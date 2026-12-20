(() => {
  const USAGE = {background:"背景介绍", result_comparison:"结果对比", method_adoption:"方法采用", method_extension:"方法扩展", resource_reuse:"资源复用", other:"其他"};
  const MOOD = {positive:"正面", neutral:"中性", negative:"负面", mixed:"混合", unknown:"未知"};
  const state = {
    data: null, page: "home", pair: null, occ: 0, selected: null,
    paused: matchMedia("(prefers-reduced-motion: reduce)").matches,
    zoom: 1, ox: 0, oy: 0, drag: null, last: null, hover: null, nodes: [], edges: [],
    filters: {work:"", usage:"", mood:"", impact:""}, readTop: 0
  };

  const $ = (id) => document.getElementById(id);
  const show = (page) => {
    state.page = page;
    ["home","progress","results","evidence"].forEach((name) => {
      $("page-" + name).classList.toggle("hidden", name !== page);
      document.querySelector(`[data-page="${name}"]`).setAttribute("aria-current", name === page ? "page" : "false");
    });
    if (page === "results") {
      drawSoon();
      window.scrollTo(0, state.readTop);
    }
    if (location.hash !== "#" + page) history.pushState(null, "", "#" + page);
  };

  function pairs() {
    const rows = state.data.pairs || [];
    return rows.filter((pair) => {
      if (state.filters.work && pair.target_id !== state.filters.work) return false;
      const occ = pair.occurrences || [];
      if (state.filters.usage && !occ.some((item) => (item.usage || []).includes(state.filters.usage))) return false;
      if (state.filters.mood && !occ.some((item) => item.sentiment === state.filters.mood)) return false;
      if (state.filters.impact && pair.impact !== state.filters.impact && !occ.some((item) => item.impact === state.filters.impact)) return false;
      return true;
    });
  }

  function uniquePairs(rows) {
    const seen = new Set();
    return rows.filter((pair) => {
      const key = pair.citing_id + "×" + pair.target_id;
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    });
  }

  function renderHome() {
    $("scholar").value = state.data.scholar.name;
    $("institution").value = state.data.scholar.institution;
  }

  function renderProgress() {
    const p = state.data.progress;
    $("progress-meta").textContent = state.data.scholar.name + " · " + state.data.scholar.institution;
    $("progress-stage").textContent = p.stage;
    $("progress-percent").textContent = p.percent + "%";
    $("progress-paper").textContent = p.current_paper;
    const statusLabel = {done:"已完成", running:"进行中", pending:"等待中"};
    $("stages").innerHTML = p.stages.map((s) => `<div class="stage"><span>${s.label}</span><span class="chip">${statusLabel[s.status] || s.status}</span></div>`).join("");
    $("failures").innerHTML = (p.failures || []).map((f) => `<p class="fail">${f.paper}<br>${f.reason} ${f.retryable ? "<button data-retry='1'>重试</button>" : ""}</p>`).join("") || "<p>当前没有失败项。</p>";
  }

  function renderStats() {
    const c = state.data.coverage;
    const items = [
      ["候选论文数", c.candidate_papers],
      ["引用处数", c.citation_occurrences],
      ["去重论文对", c.unique_pairs],
      ["公开自动 / 授权补充", c.public_auto_pairs + " / " + c.authorized_supplement_pairs]
    ];
    $("stats").innerHTML = items.map(([k,v]) => `<div class="card stat"><span class="muted">${k}</span><b>${v}</b></div>`).join("");
    $("stats").innerHTML += `<div class="card stat"><span class="muted">公开自动身份 / 人工辅助身份</span><b>${c.public_auto_identities} / ${c.human_assisted_identities}</b></div>`;
  }

  function renderDist() {
    const occ = pairs().flatMap((pair) => pair.occurrences || []);
    const usage = {};
    const mood = {};
    occ.forEach((item) => {
      (item.usage || ["other"]).forEach((u) => usage[u] = (usage[u] || 0) + 1);
      mood[item.sentiment] = (mood[item.sentiment] || 0) + 1;
    });
    $("usage-dist").innerHTML = "<b>用途分布 · 按引用处</b>" + Object.entries(USAGE).map(([k,v]) => `<p>${v} ${usage[k] || 0}</p>`).join("");
    $("mood-dist").innerHTML = "<b>情感分布 · 按引用处</b>" + Object.entries(MOOD).map(([k,v]) => `<p>${v} ${mood[k] || 0}</p>`).join("");
    $("filter-count").textContent = "筛选后论文对 " + uniquePairs(pairs()).length + "，引用处 " + occ.length + "。计数来自当前页面数据，不是未合并分支的结果。";
  }

  function buildGraph() {
    const rows = uniquePairs(pairs());
    const nodes = [{id:"scholar", title: state.data.scholar.name, kind:"scholar", x:0, y:0}];
    const edges = [];
    state.data.representatives.forEach((work, i) => {
      nodes.push({id: work.id, title: work.title, kind:"work", x:(i-0.5)*220, y:-80});
      edges.push({a:"scholar", b:work.id, dash:true, kind:"authorship"});
    });
    rows.forEach((pair, i) => {
      const angle = i * 1.7 + 0.8;
      nodes.push({id: pair.citing_id, title: pair.citing_title, kind: pair.impact === "confirmed" ? "hit" : "cite", x: Math.cos(angle)*180, y: 90 + Math.sin(angle)*40, pair});
      edges.push({a: pair.target_id, b: pair.citing_id, dash:false, kind:"citation"});
    });
    (state.data.authors || []).forEach((author) => {
      if (!nodes.some((n) => n.id === author.work)) return;
      nodes.push({id: author.id, title: author.name, kind:"identity", x: 90, y: 20, author});
      edges.push({a: author.work, b: author.id, dash:true, kind:"identity"});
    });
    state.nodes = nodes;
    state.edges = edges;
    const stillVisible = state.selected && nodes.some((n) => n.id === state.selected.id);
    if (!stillVisible) state.selected = nodes.find((n) => (n.title || "").includes("DimeRec")) || nodes.find((n) => n.kind === "cite" || n.kind === "hit") || null;
    renderSidebar();
  }

  function renderSidebar() {
    const node = state.selected;
    const box = $("sidebar");
    if (!node) { box.textContent = "当前筛选没有节点。"; return; }
    if (node.kind === "scholar" || node.kind === "work") {
      box.innerHTML = `<h2>${node.title}</h2><p class="muted">${node.kind === "scholar" ? "调研对象" : "代表作"}</p>`;
      return;
    }
    if (node.kind === "identity") {
      box.innerHTML = `<h2>${node.title}</h2><p>${node.author.detail}</p><p class="muted">身份关系与引用关系分开显示。</p>`;
      return;
    }
    const pair = node.pair;
    box.innerHTML = `<h2>${pair.citing_title}</h2><p>对应代表作：${pair.target_title}</p><p>去重后一组关系，引用处 ${pair.occurrences.length}</p>` +
      pair.occurrences.map((occ, i) => `<p><button data-occ="${i}">位置 ${i+1} · 第 ${occ.page || "?"} 页</button> ${ (occ.usage||[]).map((u)=>USAGE[u]||u).join("、") } · ${MOOD[occ.sentiment]||occ.sentiment}</p>`).join("") +
      `<p><button id="open-evidence">打开证据详情</button> <button id="open-drawer">展开抽屉</button></p>`;
  }

  function evidenceHtml(pair, index) {
    const occ = pair.occurrences[index];
    const table = occ.table ? `<table>${occ.table.rows.map((row) => "<tr>" + row.map((cell) => `<td>${cell}</td>`).join("") + "</tr>").join("")}</table>` : "<p class='muted'>本处没有表格摘录。</p>";
    const review = (occ.review || []).map((r) => `<p>第 ${r.round} 轮 · ${r.action} · 停止 ${r.stop}</p>`).join("") || "<p>无回查记录。</p>";
    return `<p>${pair.citing_title} → ${pair.target_title}</p>
      <p>章节 ${occ.section || "未知"} · 页码 ${occ.page || "未知"} · ${occ.scope === "shared_group" ? "组级评价" : "单篇"} ${occ.isolated ? "· 已隔离" : ""}</p>
      <blockquote><mark>${occ.quote}</mark></blockquote>
      <h3>表格</h3>${table}
      <h3>判断依据</h3><p>${occ.rationale}</p><p>${occ.limitations || ""}</p>
      <h3>未知原因</h3><p>${occ.unknown_reason || "无"}</p>
      <h3>回查记录</h3>${review}`;
  }

  function renderEvidence() {
    const pair = state.pair || uniquePairs(state.data.pairs).find((item) => item.citing_title.includes("DimeRec"));
    if (!pair) { $("evidence-body").textContent = "没有可展示的证据。"; return; }
    state.pair = pair;
    $("occ-switch").innerHTML = pair.occurrences.map((occ, i) => `<button data-switch="${i}">引用位置 ${i+1} · 第 ${occ.page || "?"} 页</button>`).join("");
    $("evidence-body").innerHTML = evidenceHtml(pair, state.occ);
    $("print-evidence").innerHTML = `<h2>全部引用位置</h2>${pair.occurrences.map((_, i) => evidenceHtml(pair, i)).join("<hr>")}`;
    $("drawer-body").innerHTML = "<h2>证据抽屉</h2>" + evidenceHtml(pair, state.occ);
  }

  function project(node, w, h) {
    return {x: w/2 + state.ox + node.x * state.zoom, y: h/2 + state.oy + node.y * state.zoom};
  }

  function draw() {
    const canvas = $("graph");
    if (!canvas || $("page-results").classList.contains("hidden")) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.clientWidth, h = canvas.clientHeight;
    canvas.width = w * 2; canvas.height = h * 2;
    ctx.setTransform(2,0,0,2,0,0);
    const dark = document.documentElement.getAttribute("data-theme") === "dark";
    ctx.fillStyle = dark ? "#0d1b24" : "#e8eef3";
    ctx.fillRect(0,0,w,h);
    const colors = {scholar:"#7c3aed", work:"#0284c7", hit:"#059669", cite:"#64748b", identity:"#d97706"};
    const label = dark ? "#f8fafc" : "#1c2430";
    state.edges.forEach((edge) => {
      const a = state.nodes.find((n) => n.id === edge.a);
      const b = state.nodes.find((n) => n.id === edge.b);
      if (!a || !b) return;
      const pa = project(a,w,h), pb = project(b,w,h);
      ctx.beginPath(); ctx.moveTo(pa.x, pa.y); ctx.lineTo(pb.x, pb.y);
      ctx.setLineDash(edge.dash ? [5,4] : []);
      ctx.strokeStyle = "#94a3b8"; ctx.stroke();
    });
    ctx.setLineDash([]);
    state.nodes.forEach((node) => {
      const p = project(node,w,h);
      ctx.beginPath(); ctx.arc(p.x, p.y, node === state.selected ? 12 : 8, 0, Math.PI*2);
      ctx.fillStyle = colors[node.kind] || "#fff"; ctx.fill();
      ctx.fillStyle = label; ctx.font = "12px sans-serif"; ctx.textAlign = "center";
      const short = (node.title || "").includes("DimeRec") ? "DimeRec" : (node.kind === "work" ? ((node.title || "").startsWith("RASAT") ? "RASAT" : "Sentence Embedding") : (node.title || "").slice(0, 18));
      ctx.fillText(short, p.x, p.y - 14);
    });
    if (!state.paused) {
      state.nodes.forEach((node, i) => { if (node.kind !== "scholar") node.y += Math.sin(Date.now()/800 + i) * 0.04; });
      requestAnimationFrame(draw);
    }
  }
  function drawSoon() { requestAnimationFrame(draw); }

  function hit(ev) {
    const canvas = $("graph");
    const rect = canvas.getBoundingClientRect();
    const x = ev.clientX - rect.left, y = ev.clientY - rect.top;
    return [...state.nodes].reverse().find((node) => {
      const p = project(node, canvas.clientWidth, canvas.clientHeight);
      return Math.hypot(p.x - x, p.y - y) < 14;
    });
  }

  async function loadData() {
    const params = new URLSearchParams(location.search);
    if (params.get("run") === "1") {
      try {
        const claims = await fetch("run/claims.json").then((r) => { if (!r.ok) throw new Error("no claims"); return r.json(); });
        const summary = await fetch("run/summary.json").then((r) => r.ok ? r.json() : {});
        state.data = fromRun(claims, summary);
        $("notice").textContent = "已载入本地运行目录。判断来自该次报告，不是占位演示。";
        return;
      } catch (err) {
        $("notice").textContent = "本地运行目录不可用，已回退到占位演示。";
      }
    }
    state.data = await fetch("demo.json").then((r) => r.json());
    $("notice").textContent = state.data.notice;
  }

  function fromRun(claims, summary) {
    const groups = new Map();
    claims.forEach((claim) => {
      const key = claim.citing + "×" + claim.target;
      if (!groups.has(key)) groups.set(key, {citing_id: claim.citing, citing_title: claim.paper, target_id: claim.target, target_title: claim.target, relation:"citation", impact: claim.impact, occurrences: []});
      groups.get(key).occurrences.push({
        id: claim.evidence_id, section: (claim.location || {}).section, page: (claim.location || {}).page_start,
        usage: claim.labels || [], sentiment: claim.sentiment, impact: claim.impact, scope: claim.scope,
        quote: ((claim.quotes || [])[0] || {}).quote || "", rationale: claim.reason || "", limitations: claim.limitations || "",
        table: (claim.table_rows || [])[0] || null, review: (claim.steps || []).map((step, i) => ({round: i+1, action: step, stop: claim.stop})),
        unknown_reason: claim.impact === "unknown" ? (claim.limitations || "影响未知") : ""
      });
    });
    const pairs = [...groups.values()];
    return {
      data_kind: "run",
      notice: "本地报告",
      scholar: {name: "本地报告学者", institution: ""},
      representatives: [...new Set(pairs.map((p) => p.target_id))].map((id) => ({id, title: id})),
      coverage: {
        candidate_papers: summary.candidates || pairs.length,
        located_papers: (summary.coverage || {}).context_ready || 0,
        citation_occurrences: claims.length,
        unique_pairs: pairs.length,
        public_auto_pairs: pairs.length,
        authorized_supplement_pairs: 0,
        human_assisted_identities: summary.supplemental_records || 0,
        public_auto_identities: (summary.identity || {}).verified || 0
      },
      progress: {stage: "报告导出", percent: 100, current_paper: "已完成", stages: [{id:"report", label:"报告导出", status:"done"}], failures: []},
      authors: [],
      pairs
    };
  }

  function bind() {
    document.querySelectorAll("[data-page]").forEach((btn) => btn.onclick = () => show(btn.dataset.page));
    $("start").onclick = () => show("progress");
    $("open-progress").onclick = () => show("progress");
    $("theme").onclick = () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
    };
    $("motion").onclick = () => {
      state.paused = !state.paused;
      document.documentElement.setAttribute("data-motion", state.paused ? "reduce" : "full");
      if (!state.paused) drawSoon();
    };
    $("pause").onclick = () => {
      state.paused = !state.paused;
      $("pause").textContent = state.paused ? "继续" : "暂停";
      $("pause").setAttribute("aria-pressed", state.paused ? "true" : "false");
      if (!state.paused) drawSoon();
    };
    $("reset").onclick = () => { state.zoom = 1; state.ox = 0; state.oy = 0; state.filters = {work:"", usage:"", mood:"", impact:""}; ["filter-work","filter-usage","filter-mood","filter-impact"].forEach((id) => $(id).value = ""); refreshResults(); };
    $("export").onclick = () => {
      const blob = new Blob([document.documentElement.outerHTML], {type:"text/html"});
      const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "dashboard-export.html"; a.click();
    };
    ["filter-work","filter-usage","filter-mood","filter-impact"].forEach((id) => $(id).onchange = () => {
      state.filters = {work: $("filter-work").value, usage: $("filter-usage").value, mood: $("filter-mood").value, impact: $("filter-impact").value};
      refreshResults();
    });
    $("sidebar").onclick = (ev) => {
      if (ev.target.dataset.occ) { state.occ = Number(ev.target.dataset.occ); state.pair = state.selected.pair; renderEvidence(); show("evidence"); }
      if (ev.target.id === "open-evidence") { state.pair = state.selected.pair; state.occ = 0; renderEvidence(); show("evidence"); }
      if (ev.target.id === "open-drawer") { state.pair = state.selected.pair; renderEvidence(); $("drawer").classList.remove("hidden"); }
    };
    $("occ-switch").onclick = (ev) => { if (ev.target.dataset.switch) { state.occ = Number(ev.target.dataset.switch); renderEvidence(); } };
    $("back-graph").onclick = () => show("results");
    $("close-drawer").onclick = () => $("drawer").classList.add("hidden");
    $("failures").onclick = (ev) => { if (ev.target.dataset.retry) ev.target.textContent = "演示未真正重试"; };
    window.addEventListener("hashchange", () => {
      const page = (location.hash || "#home").slice(1);
      if (["home","progress","results","evidence"].includes(page) && page !== state.page) show(page);
    });
    const canvas = $("graph");
    canvas.onpointerdown = (ev) => { state.drag = hit(ev) || "pan"; state.last = ev; canvas.setPointerCapture(ev.pointerId); if (state.drag !== "pan") { state.selected = state.drag; renderSidebar(); } };
    canvas.onpointermove = (ev) => {
      state.hover = hit(ev);
      canvas.title = state.hover ? state.hover.title : "";
      if (!state.drag) return;
      const dx = ev.clientX - state.last.clientX, dy = ev.clientY - state.last.clientY;
      if (state.drag === "pan") { state.ox += dx; state.oy += dy; }
      else { state.drag.x += dx / state.zoom; state.drag.y += dy / state.zoom; }
      state.last = ev; if (state.paused) draw();
    };
    canvas.onpointerup = () => { state.drag = null; };
    canvas.onwheel = (ev) => { ev.preventDefault(); state.zoom = Math.min(2.4, Math.max(0.5, state.zoom * Math.exp(-ev.deltaY * 0.001))); if (state.paused) draw(); };
    window.addEventListener("beforeprint", () => { document.querySelectorAll("details").forEach((d) => d.open = true); draw(); });
  }

  function refreshResults() {
    const select = $("filter-work");
    if (select.options.length === 1) state.data.representatives.forEach((work) => select.add(new Option(work.title, work.id)));
    renderStats(); renderDist(); buildGraph(); drawSoon();
  }

  loadData().then(() => {
    renderHome(); renderProgress(); refreshResults(); renderEvidence(); bind();
    $("pause").textContent = state.paused ? "继续" : "暂停";
    const initial = (location.hash || "#home").slice(1);
    show(["home","progress","results","evidence"].includes(initial) ? initial : "home");
    if (state.paused) document.documentElement.setAttribute("data-motion", "reduce");
  });
})();
