(() => {
  const USAGE = {background:"背景介绍", result_comparison:"结果对比", method_adoption:"方法采用", method_extension:"方法扩展", resource_reuse:"资源复用", other:"其他"};
  const MOOD = {positive:"正面", neutral:"中性", negative:"负面", mixed:"混合", unknown:"未知"};
  const state = {
    data: null, page: "home", pair: null, occ: 0, selected: null,
    paused: matchMedia("(prefers-reduced-motion: reduce)").matches,
    zoom: 1, ox: 0, oy: 0, drag: null, last: null, hover: null, nodes: [], edges: [],
    filters: {work:"", usage:"", mood:"", impact:"", isolated:false}, readTop: 0,
    labelGap: 240, poll: null
  };

  const $ = (id) => document.getElementById(id);
  const esc = (value) => String(value == null ? "" : value).replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[ch]));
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

  function visibleOccurrences(pair) {
    const rows = pair.occurrences || [];
    return state.filters.isolated ? rows : rows.filter((item) => !item.isolated);
  }

  function pairs() {
    const rows = state.data.pairs || [];
    return rows.filter((pair) => {
      if (state.filters.work && pair.target_id !== state.filters.work) return false;
      const occ = visibleOccurrences(pair);
      if (!occ.length) return false;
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
    $("scholar").value = state.data.scholar.name.replace(/（.*）$/, "") || state.data.scholar.name;
    $("institution").value = state.data.scholar.institution;
  }

  function renderProgress() {
    const p = state.data.progress || {};
    $("progress-meta").textContent = state.data.scholar.name + " · " + state.data.scholar.institution;
    $("progress-stage").textContent = p.stage || "";
    $("progress-percent").textContent = (p.percent || 0) + "%";
    $("progress-paper").textContent = p.current_paper || "";
    const statusLabel = {done:"已完成", running:"进行中", pending:"等待中"};
    $("stages").innerHTML = (p.stages || []).map((s) => `<div class="stage"><span>${esc(s.label)}</span><span class="chip">${statusLabel[s.status] || esc(s.status)}</span></div>`).join("");
    $("failures").innerHTML = (p.failures || []).map((f) => `<p class="fail">${esc(f.paper)}<br>${esc(f.reason)} ${f.retryable ? "<button data-retry='1'>重试</button>" : ""}</p>`).join("") || "<p>当前没有失败项。</p>";
  }

  function renderStats() {
    const c = state.data.coverage || {};
    const items = [
      ["候选论文", c.candidate_papers],
      ["获得全文", c.fulltext_papers == null ? "—" : c.fulltext_papers],
      ["完成定位", c.located_papers],
      ["引用处 / 有效 / 隔离", (c.citation_occurrences || 0) + " / " + (c.valid_occurrences == null ? "—" : c.valid_occurrences) + " / " + (c.isolated_occurrences == null ? "—" : c.isolated_occurrences)],
      ["去重论文对", c.unique_pairs],
      ["公开自动 / 授权补充", (c.public_auto_pairs || 0) + " / " + (c.authorized_supplement_pairs || 0)]
    ];
    $("stats").innerHTML = items.map(([k,v]) => `<div class="card stat"><span class="muted">${k}</span><b>${v}</b></div>`).join("");
    $("stats").innerHTML += `<div class="card stat"><span class="muted">公开自动身份 / 人工辅助身份</span><b>${c.public_auto_identities || 0} / ${c.human_assisted_identities || 0}</b></div>`;
    $("funnel").textContent = "覆盖漏斗：候选 " + (c.candidate_papers || 0) + " → 全文 " + (c.fulltext_papers == null ? "未记录" : c.fulltext_papers) + " → 定位 " + (c.located_papers || 0) + " → 有效语境 " + (c.valid_occurrences == null ? "未记录" : c.valid_occurrences) + "。隔离记录单独计数，不进入有效分布。";
  }

  function renderDist() {
    const occ = pairs().flatMap((pair) => visibleOccurrences(pair));
    const usage = {};
    const mood = {};
    occ.forEach((item) => {
      (item.usage || ["other"]).forEach((u) => usage[u] = (usage[u] || 0) + 1);
      mood[item.sentiment] = (mood[item.sentiment] || 0) + 1;
    });
    $("usage-dist").innerHTML = "<b>用途分布 · 按引用处</b>" + Object.entries(USAGE).map(([k,v]) => `<p>${v} ${usage[k] || 0}</p>`).join("");
    $("mood-dist").innerHTML = "<b>情感分布 · 按引用处</b>" + Object.entries(MOOD).map(([k,v]) => `<p>${v} ${mood[k] || 0}</p>`).join("");
    $("filter-count").textContent = "筛选后论文对 " + uniquePairs(pairs()).length + "，引用处 " + occ.length + "。默认不含隔离记录。计数来自当前页面数据，不是未合并分支的结果。";
  }

  function buildGraph() {
    const rows = uniquePairs(pairs());
    const cols = rows.length > 12 ? 3 : Math.max(1, rows.length || 1);
    const colGap = rows.length > 12 ? 250 : 280;
    const rowGap = 38;
    const rowCount = Math.max(1, Math.ceil(rows.length / cols));
    state.labelGap = colGap;
    const header = 108;
    const total = header + (rowCount - 1) * rowGap;
    const top = -total / 2;
    const gridTop = top + header;
    const nodes = [{id:"scholar", title: state.data.scholar.name, kind:"scholar", x:0, y: top + 8}];
    const edges = [];
    state.data.representatives.forEach((work, i) => {
      const x = state.data.representatives.length === 1 ? 0 : (i - (state.data.representatives.length - 1) / 2) * 260;
      nodes.push({id: work.id, title: work.title, kind:"work", x, y: top + 54});
      edges.push({a:"scholar", b:work.id, dash:true, kind:"authorship"});
    });
    rows.forEach((pair, i) => {
      const col = i % cols;
      const row = Math.floor(i / cols);
      nodes.push({
        id: pair.citing_id,
        title: pair.citing_title,
        kind: pair.impact === "confirmed" ? "hit" : "cite",
        x: (col - (cols - 1) / 2) * colGap,
        y: gridTop + row * rowGap,
        pair
      });
      edges.push({a: pair.target_id, b: pair.citing_id, dash:false, kind:"citation"});
    });
    (state.data.authors || []).forEach((author, i) => {
      const work = nodes.find((n) => n.id === author.work);
      if (!work) return;
      nodes.push({id: author.id, title: author.name, kind:"identity", x: work.x + 78, y: work.y + 8 + i * 18, author});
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
      box.innerHTML = `<h2>${esc(node.title)}</h2><p class="muted">${node.kind === "scholar" ? "调研对象" : "代表作"}</p>`;
      return;
    }
    if (node.kind === "identity") {
      box.innerHTML = `<h2>${esc(node.title)}</h2><p>${esc(node.author.detail)}</p><p class="muted">身份关系与引用关系分开显示。</p>`;
      return;
    }
    const pair = node.pair;
    const occ = visibleOccurrences(pair);
    box.innerHTML = `<h2>${esc(pair.citing_title)}</h2><p>对应代表作：${esc(pair.target_title)}</p><p>去重后一组关系，引用处 ${occ.length}，论文对影响 ${esc(pair.impact)}</p>` +
      occ.map((item, i) => `<p><button data-occ="${i}">位置 ${i+1} · 第 ${item.page || "?"} 页</button> ${ (item.usage||[]).map((u)=>USAGE[u]||u).join("、") } · ${MOOD[item.sentiment]||item.sentiment}${item.isolated ? " · 已隔离" : ""}</p>`).join("") +
      `<p><button id="open-evidence">打开证据详情</button> <button id="open-drawer">展开抽屉</button></p>`;
  }

  function tableHtml(table) {
    if (!table || !table.rows) return "<p class='muted'>本处没有表格摘录。</p>";
    return `<table>${table.rows.map((row) => "<tr>" + row.map((cell) => `<td>${esc(cell)}</td>`).join("") + "</tr>").join("")}</table>`;
  }

  function evidenceHtml(pair, index) {
    const occ = visibleOccurrences(pair)[index] || pair.occurrences[index];
    if (!occ) return "<p>没有可展示的证据。</p>";
    const review = (occ.review || []).map((r) => `<p>第 ${esc(r.round)} 轮 · ${esc(r.action)} · 停止 ${esc(r.stop)}</p>`).join("") || "<p>无回查记录。</p>";
    const source = occ.source ? `<p>来源：<a href="${esc(occ.source)}" target="_blank" rel="noreferrer">${esc(occ.source)}</a>${occ.page ? " · 第 " + esc(occ.page) + " 页" : ""}</p>` : "";
    return `<p>${esc(pair.citing_title)} → ${esc(pair.target_title)}</p>
      <p>章节 ${esc(occ.section || "未知")} · 页码 ${esc(occ.page || "未知")}${occ.page_end && occ.page_end !== occ.page ? "–" + esc(occ.page_end) : ""} · 段落 ${esc(occ.paragraph_id || "未记录")} · ${occ.scope === "shared_group" ? "组级评价" : "单篇"} ${occ.isolated ? "· 已隔离" : ""}</p>
      ${source}
      <blockquote><mark>${esc(occ.quote)}</mark></blockquote>
      <h3>表格</h3>${tableHtml(occ.table)}
      <h3>判断依据</h3><p>${esc(occ.rationale)}</p><p>${esc(occ.limitations || "")}</p>
      <h3>未知原因</h3><p>${esc(occ.unknown_reason || "无")}</p>
      <h3>回查记录</h3>${review}`;
  }

  function renderEvidence() {
    const pair = state.pair || uniquePairs(state.data.pairs).find((item) => item.citing_title.includes("DimeRec"));
    if (!pair) { $("evidence-body").textContent = "没有可展示的证据。"; return; }
    state.pair = pair;
    const occ = visibleOccurrences(pair);
    $("occ-switch").innerHTML = occ.map((item, i) => `<button data-switch="${i}">引用位置 ${i+1} · 第 ${item.page || "?"} 页</button>`).join("");
    $("evidence-body").innerHTML = evidenceHtml(pair, state.occ);
    $("print-evidence").innerHTML = `<h2>全部引用位置</h2>${occ.map((_, i) => evidenceHtml(pair, i)).join("<hr>")}`;
    $("drawer-body").innerHTML = "<h2>证据抽屉</h2>" + evidenceHtml(pair, state.occ);
  }

  function project(node, w, h) {
    return {x: w/2 + state.ox + node.x * state.zoom, y: h/2 + state.oy + node.y * state.zoom};
  }

  function fitLabel(ctx, text, maxWidth) {
    const value = text || "";
    if (ctx.measureText(value).width <= maxWidth) return value;
    let out = value;
    while (out.length > 1 && ctx.measureText(out + "…").width > maxWidth) out = out.slice(0, -1);
    return out + "…";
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
    const maxWidth = Math.max(0, state.labelGap * state.zoom - 20);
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
    state.nodes.forEach((node, i) => {
      const p = project(node,w,h);
      const bob = state.paused || node.kind === "scholar" ? 0 : Math.sin(Date.now()/800 + i) * 2;
      ctx.beginPath(); ctx.arc(p.x, p.y + bob, node === state.selected ? 12 : 8, 0, Math.PI*2);
      ctx.fillStyle = colors[node.kind] || "#fff"; ctx.fill();
      if (maxWidth < 48) return;
      ctx.font = "12px sans-serif"; ctx.textAlign = "center";
      const text = fitLabel(ctx, node.title, maxWidth);
      const tw = ctx.measureText(text).width;
      ctx.fillStyle = dark ? "rgba(13,27,36,0.88)" : "rgba(255,255,255,0.9)";
      ctx.fillRect(p.x - tw / 2 - 3, p.y + bob + 10, tw + 6, 16);
      ctx.fillStyle = label;
      ctx.fillText(text, p.x, p.y + bob + 22);
    });
    if (!state.paused) requestAnimationFrame(draw);
  }
  function drawSoon() { requestAnimationFrame(draw); }

  function hit(ev) {
    const canvas = $("graph");
    const rect = canvas.getBoundingClientRect();
    const x = ev.clientX - rect.left, y = ev.clientY - rect.top;
    return [...state.nodes].reverse().find((node) => {
      const p = project(node, canvas.clientWidth, canvas.clientHeight);
      const onNode = Math.hypot(p.x - x, p.y - y) < 16;
      const onLabel = Math.abs(x - p.x) < Math.min(120, state.labelGap * state.zoom / 2) && y >= p.y + 8 && y <= p.y + 28;
      return onNode || onLabel;
    });
  }

  function showTip(node, ev) {
    const tip = $("graph-tip");
    if (!node || !node.title) {
      tip.classList.add("hidden");
      tip.textContent = "";
      return;
    }
    tip.textContent = node.title;
    tip.classList.remove("hidden");
    const wrap = $("graph").parentElement.getBoundingClientRect();
    const left = Math.max(8, Math.min(ev.clientX - wrap.left + 14, wrap.width - 280));
    const top = Math.max(8, Math.min(ev.clientY - wrap.top + 14, wrap.height - 56));
    tip.style.left = left + "px";
    tip.style.top = top + "px";
  }

  async function readJson(url) {
    const response = await fetch(url);
    if (!response.ok) return null;
    return response.json();
  }

  function scholarFields(selection) {
    const spec = (selection && selection.spec) || {};
    const name = String(spec.scholar_name || "").trim();
    const english = String(spec.english_name || "").trim();
    const institution = String(spec.institution || "").trim();
    let display = "";
    if (name && english && name !== english) display = name + "（" + english + "）";
    else display = name || english;
    return {
      name: display || "报告未记录学者",
      institution: institution || "报告未记录机构"
    };
  }

  async function loadWorkTitles(claims) {
    const titles = {};
    const ids = [...new Set(claims.map((claim) => claim.target).filter(Boolean))];
    await Promise.all(ids.map(async (id) => {
      const arxiv = (String(id).match(/arxiv\.([0-9.]+)/i) || [])[1];
      if (!arxiv) return;
      const data = await readJson("run/" + arxiv + ".json");
      if (data && data.title) titles[id] = data.title;
    }));
    return titles;
  }

  function tableView(tableRows) {
    if (!tableRows || !tableRows.length) return null;
    if (tableRows[0] && tableRows[0].rows) return tableRows[0];
    const rows = [["方法或设置", "指标", "页码"]];
    tableRows.forEach((item) => {
      const metrics = item.metrics || {};
      const metricText = typeof metrics === "object" ? Object.entries(metrics).map(([k,v]) => k + " " + v).join("；") : String(metrics);
      rows.push([item.approach || item.caption || "", metricText, item.page || ""]);
    });
    return {caption: "原文表格", rows};
  }

  function pairImpact(occurrences) {
    const valid = occurrences.filter((row) => !row.isolated);
    const rows = valid.length ? valid : occurrences;
    if (rows.some((row) => row.impact === "confirmed")) return "confirmed";
    if (rows.some((row) => row.impact === "unknown")) return "unknown";
    return "not_observed";
  }

  async function loadCase(claim) {
    const contextId = (((claim.quotes || [])[0] || {}).context_id) || "";
    if (contextId) {
      const byContext = await readJson("run/cases/" + contextId + ".json");
      if (byContext) return byContext;
    }
    return {};
  }

  async function loadData() {
    if (window.DASHBOARD_DATA) {
      state.data = window.DASHBOARD_DATA;
      $("notice").textContent = state.data.notice || "已载入导出报告。";
      return;
    }
    const params = new URLSearchParams(location.search);
    if (params.get("run") === "1") {
      try {
        const mapped = await readJson("run/dashboard.json");
        if (mapped && mapped.pairs) {
          state.data = mapped;
          $("notice").textContent = "已载入本地运行目录。判断来自该次报告，不是占位演示。";
          return;
        }
        const claims = await fetch("run/claims.json").then((r) => { if (!r.ok) throw new Error("no claims"); return r.json(); });
        const summary = await fetch("run/summary.json").then((r) => r.ok ? r.json() : {});
        const selection = await readJson("run/selection.json");
        const titles = await loadWorkTitles(claims);
        const cases = {};
        await Promise.all(claims.map(async (claim) => { cases[claim.evidence_id] = await loadCase(claim); }));
        const people = await readJson("run/people.json") || [];
        const supplemental = await readJson("run/supplemental_identities.json") || [];
        state.data = fromRun(claims, summary, selection, titles, cases, people, supplemental);
        $("notice").textContent = "已载入本地运行目录。判断来自该次报告，不是占位演示。";
        return;
      } catch (err) {
        $("notice").textContent = "本地运行目录不可用，已回退到占位演示。";
      }
    }
    state.data = await fetch("demo.json").then((r) => r.json());
    $("notice").textContent = state.data.notice;
  }

  function fromRun(claims, summary, selection, titles, cases, people, supplemental) {
    const groups = new Map();
    claims.forEach((claim) => {
      const key = claim.citing + "×" + claim.target;
      const caseRow = cases[claim.evidence_id] || {};
      const isolated = claim.stop === "link_conflict";
      if (!groups.has(key)) groups.set(key, {citing_id: claim.citing, citing_title: claim.paper, target_id: claim.target, target_title: titles[claim.target] || claim.target, relation:"citation", impact: claim.impact, occurrences: []});
      const reviewSource = caseRow.trace || caseRow.actions || claim.steps || [];
      groups.get(key).occurrences.push({
        id: claim.evidence_id, section: (claim.location || {}).section, page: (claim.location || {}).page_start,
        page_end: (claim.location || {}).page_end, paragraph_id: (claim.location || {}).paragraph_id,
        usage: claim.labels || [], sentiment: claim.sentiment, impact: claim.impact, scope: claim.scope,
        quote: ((claim.quotes || [])[0] || {}).quote || "", source: claim.source || "",
        rationale: caseRow.rationale || claim.rationale || claim.reason || "", limitations: claim.limitations || "",
        table: tableView(claim.table_rows || []), isolated,
        review: reviewSource.map((step, i) => ({round: i+1, action: typeof step === "string" ? step : (step.query || step.action || step.mode || ""), stop: claim.stop})),
        unknown_reason: claim.impact === "unknown" ? (claim.limitations || "影响未知") : ""
      });
    });
    const pairs = [...groups.values()].map((pair) => Object.assign(pair, {impact: pairImpact(pair.occurrences)}));
    const authors = [];
    (people || []).forEach((person) => {
      if (person.status === "verified") authors.push({id: person.id, name: person.name, work: person.work, kind: "identity", detail: ((person.evidence || {}).title || "公开来源已核验")});
    });
    (supplemental || []).forEach((record) => {
      if (record.status === "corroborated") {
        const entry = record.entry || {};
        authors.push({id: entry.author_id, name: entry.name_local, work: entry.work, kind: "identity", detail: "辅助核验 · " + (entry.title || "")});
      }
    });
    const valid = summary.valid == null ? claims.filter((claim) => claim.stop !== "link_conflict").length : summary.valid;
    const isolated = summary.isolated == null ? claims.filter((claim) => claim.stop === "link_conflict").length : summary.isolated;
    const missing = (summary.coverage || {}).fulltext_missing;
    return {
      data_kind: "run",
      notice: "本地报告",
      scholar: scholarFields(selection),
      representatives: [...new Set(pairs.map((p) => p.target_id))].map((id) => ({id, title: titles[id] || id})),
      coverage: {
        candidate_papers: summary.candidates || pairs.length,
        fulltext_papers: missing == null ? ((summary.coverage || {}).context_ready || 0) : (summary.candidates || 0) - missing,
        located_papers: (summary.coverage || {}).context_ready || 0,
        citation_occurrences: claims.length,
        valid_occurrences: valid,
        isolated_occurrences: isolated,
        unique_pairs: pairs.length,
        public_auto_pairs: pairs.length,
        authorized_supplement_pairs: 0,
        human_assisted_identities: summary.supplemental_records || 0,
        public_auto_identities: (summary.identity || {}).verified || 0
      },
      progress: {stage: "报告导出", percent: 100, current_paper: "已完成", stages: [{id:"report", label:"报告导出", status:"done"}], failures: []},
      authors,
      pairs
    };
  }

  function applyJob(job) {
    state.data.progress = {
      stage: job.stage || job.status,
      percent: job.percent || 0,
      current_paper: job.current_paper || job.scholar || "",
      stages: job.stages || [],
      failures: job.failures || (job.error ? [{paper: job.scholar, reason: job.error, retryable: true}] : [])
    };
    if (job.scholar) state.data.scholar = {name: job.scholar, institution: job.institution || state.data.scholar.institution};
    renderProgress();
  }

  async function pollJob() {
    const job = await readJson("/api/status");
    if (!job) return;
    applyJob(job);
    if (job.status === "done") {
      clearInterval(state.poll);
      state.poll = null;
      const mapped = await readJson("run/dashboard.json");
      if (mapped) {
        state.data = mapped;
        $("notice").textContent = "已载入本次真实调查结果。";
        renderHome(); renderProgress(); refreshResults(); renderEvidence();
        show("results");
      }
    }
    if (job.status === "failed") {
      clearInterval(state.poll);
      state.poll = null;
    }
  }

  async function startInvestigation() {
    const payload = {
      scholar: $("scholar").value.trim(),
      institution: $("institution").value.trim(),
      homepage: ($("homepage") && $("homepage").value.trim()) || ""
    };
    show("progress");
    try {
      const response = await fetch("/api/investigate", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)});
      const job = await response.json();
      if (!response.ok) {
        applyJob({status: "failed", stage: "未能启动", percent: 0, scholar: payload.scholar, institution: payload.institution, error: job.error || "调查服务不可用", failures: [{paper: payload.scholar, reason: job.error || "请通过 python D/serve_dashboard.py 打开网站。在线调查还需要密钥和 GROBID。", retryable: true}]});
        return;
      }
      applyJob(job);
      if (state.poll) clearInterval(state.poll);
      state.poll = setInterval(pollJob, 1500);
    } catch (err) {
      applyJob({status: "failed", stage: "未能启动", percent: 0, error: String(err), failures: [{paper: payload.scholar, reason: "当前页面没有连上调查服务。请用 python D/serve_dashboard.py 打开。", retryable: true}]});
    }
  }

  async function exportStandalone() {
    const css = await fetch("styles.css").then((r) => r.ok ? r.text() : "");
    const script = window.DASHBOARD_DATA ? "" : await fetch("app.js").then((r) => r.ok ? r.text() : "");
    const inlineScript = script || Array.from(document.scripts).map((node) => node.textContent).filter((text) => text.includes("DASHBOARD_DATA") || text.includes("loadData")).join("\n");
    const data = JSON.stringify(state.data).replace(/</g, "\\u003c");
    const endScript = "</scr" + "ipt>";
    const body = document.body.outerHTML.replace(/<script src="app.js"><\/script>/, "<script>window.DASHBOARD_DATA=" + data + ";" + endScript + "<script>" + inlineScript + endScript);
    const page = "<!doctype html><html lang='zh'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width, initial-scale=1'><title>学者引用调查</title><style>" + css + "</style></head>" + body;
    const blob = new Blob([page], {type:"text/html"});
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "dashboard-export.html"; a.click();
  }

  function bind() {
    document.querySelectorAll("[data-page]").forEach((btn) => btn.onclick = () => show(btn.dataset.page));
    $("start").onclick = () => startInvestigation();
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
    $("reset").onclick = () => { state.zoom = 1; state.ox = 0; state.oy = 0; state.filters = {work:"", usage:"", mood:"", impact:"", isolated:false}; ["filter-work","filter-usage","filter-mood","filter-impact"].forEach((id) => $(id).value = ""); $("filter-isolated").checked = false; refreshResults(); };
    $("export").onclick = () => exportStandalone();
    ["filter-work","filter-usage","filter-mood","filter-impact"].forEach((id) => $(id).onchange = () => {
      state.filters = {work: $("filter-work").value, usage: $("filter-usage").value, mood: $("filter-mood").value, impact: $("filter-impact").value, isolated: $("filter-isolated").checked};
      refreshResults();
    });
    $("filter-isolated").onchange = () => {
      state.filters.isolated = $("filter-isolated").checked;
      refreshResults();
    };
    $("sidebar").onclick = (ev) => {
      if (ev.target.dataset.occ) { state.occ = Number(ev.target.dataset.occ); state.pair = state.selected.pair; renderEvidence(); show("evidence"); }
      if (ev.target.id === "open-evidence") { state.pair = state.selected.pair; state.occ = 0; renderEvidence(); show("evidence"); }
      if (ev.target.id === "open-drawer") { state.pair = state.selected.pair; renderEvidence(); $("drawer").classList.remove("hidden"); }
    };
    $("occ-switch").onclick = (ev) => { if (ev.target.dataset.switch) { state.occ = Number(ev.target.dataset.switch); renderEvidence(); } };
    $("back-graph").onclick = () => show("results");
    $("close-drawer").onclick = () => $("drawer").classList.add("hidden");
    $("failures").onclick = async (ev) => {
      if (!ev.target.dataset.retry) return;
      ev.target.textContent = "正在重试";
      try {
        const response = await fetch("/api/retry", {method: "POST"});
        const job = await response.json();
        applyJob(job);
        if (state.poll) clearInterval(state.poll);
        state.poll = setInterval(pollJob, 1500);
      } catch (err) {
        ev.target.textContent = "重试失败";
      }
    };
    window.addEventListener("hashchange", () => {
      const page = (location.hash || "#home").slice(1);
      if (["home","progress","results","evidence"].includes(page) && page !== state.page) show(page);
    });
    const canvas = $("graph");
    canvas.onpointerdown = (ev) => { state.drag = hit(ev) || "pan"; state.last = ev; canvas.setPointerCapture(ev.pointerId); if (state.drag !== "pan") { state.selected = state.drag; renderSidebar(); } };
    canvas.onpointermove = (ev) => {
      state.hover = hit(ev);
      canvas.title = state.hover ? state.hover.title : "";
      showTip(state.hover, ev);
      if (!state.drag) return;
      const dx = ev.clientX - state.last.clientX, dy = ev.clientY - state.last.clientY;
      if (state.drag === "pan") { state.ox += dx; state.oy += dy; }
      else { state.drag.x += dx / state.zoom; state.drag.y += dy / state.zoom; }
      state.last = ev; if (state.paused) draw();
    };
    canvas.onpointerleave = () => { state.hover = null; showTip(null); };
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
