(() => {
  const USAGE = {background:"背景介绍", result_comparison:"结果对比", method_adoption:"方法采用", method_extension:"方法扩展", resource_reuse:"资源复用", other:"其他"};
  const MOOD = {positive:"正面", neutral:"中性", negative:"负面", mixed:"混合", unknown:"未知"};
  const state = {
    data: null, page: "home", pair: null, occ: 0, selected: null,
    paused: matchMedia("(prefers-reduced-motion: reduce)").matches,
    zoom: 1, ox: 0, oy: 0, drag: null, last: null, hover: null, nodes: [], edges: [],
    filters: {work:"", usage:"", mood:"", impact:"", isolated:false, source:"", identity:""}, readTop: 0,
    labelGap: 240, poll: null, graphVisible: true, ripples: []
  };

  const $ = (id) => document.getElementById(id);
  const esc = (value) => String(value == null ? "" : value).replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[ch]));
  const pages = ["home", "setup", "progress", "results", "evidence", "export"];
  const outcomes = {confirmed:"正向影响", not_observed:"未体现", unknown:"未知"};
  const selectedUsage = (item) => (item.usage || []).map((label) => USAGE[label] || label).join("、") || "用途未知";
  const venue = (item) => item.authorized ? "授权补充" : "公开自动";
  const pageLabel = (item) => item.page ?
    "第 " + item.page + (item.page_end && item.page_end !== item.page ? "–" + item.page_end : "") + " 页" :
    "页码未知";
  const show = (page) => {
    window.finishAtlasIntro?.();
    state.page = page;
    pages.forEach((name) => {
      $("page-" + name).classList.toggle("hidden", name !== page);
      document.querySelector(`[data-page="${name}"]`)?.setAttribute("aria-current", name === page ? "page" : "false");
    });
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
      const section = $("page-" + page);
      section.getAnimations().forEach(animation => animation.cancel());
      window.atlasReveal(page);
    }
    if (page === "setup") $("setup-scholar").textContent = [$("scholar").value, $("institution").value].filter(Boolean).join(" · ");
    if (page === "export") updateExport();
    if (page === "results") {
      state.edgeStart = performance.now();
      drawSoon();
      window.scrollTo(0, state.readTop);
    } else { window.scrollTo(0, 0); }
    if (location.hash !== "#" + page) history.pushState(null, "", "#" + page);
  };

  function visibleOccurrences(pair) {
    return (pair.occurrences || []).filter((item) =>
      (state.filters.isolated || !item.isolated) &&
      (!state.filters.source || venue(item) === (state.filters.source === "public" ? "公开自动" : "授权补充")) &&
      (!state.filters.usage || (item.usage || []).includes(state.filters.usage)) &&
      (!state.filters.mood || item.sentiment === state.filters.mood) &&
      (!state.filters.impact || item.impact === state.filters.impact)
    );
  }

  function pairs() {
    return (state.data.pairs || []).filter((pair) =>
      (!state.filters.work || pair.target_id === state.filters.work) &&
      (!state.filters.identity || (state.data.authors || []).some(author =>
        !author.human_assisted && author.work === pair.citing_id &&
        (state.filters.identity === "verified" || author.timing === state.filters.identity))) &&
      visibleOccurrences(pair).length
    );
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
    const cards = document.querySelectorAll(".orbit-card span");
    const active = (state.data.pairs || []).filter(pair => pair.occurrences.some(item => !item.isolated));
    const example = active.find(pair => pair.occurrences.filter(item => !item.isolated).length > 1) || active[0];
    if (cards.length > 1) {
      const label = (title, max) => title.length > max ? title.slice(0, max - 1).trimEnd() + "…" : title;
      const target = example?.target_title || state.data.representatives?.[0]?.title || "选择学者的代表作";
      const count = example?.occurrences.filter(item => !item.isolated).length;
      cards[0].textContent = label(target, 56);
      cards[0].title = target;
      cards[1].textContent = example ? label(example.citing_title, 29) + " · " + count + " 处引用" : "定位论文中的引用";
      cards[1].title = example?.citing_title || "";
    }
    $("scholar").value = state.data.scholar.name.replace(/（.*）$/, "") || state.data.scholar.name;
    $("institution").value = state.data.scholar.institution;
    $("browse-demo").textContent = state.data.data_kind === "sample" ? "浏览公开案例 ↗" : "查看调查报告 ↗";
  }

  function renderProgress() {
    const p = state.data.progress || {};
    $("progress-meta").textContent = state.data.scholar.name + " · " + state.data.scholar.institution;
    $("progress-stage").textContent = p.stage || "";
    $("progress-title").textContent = p.status === "running" ? "正在沿着引用，寻找证据。" : p.status === "failed" ? "调查暂未完成" : "调查过程";
    $("page-progress").dataset.status = p.status || "idle";
    $("progress-bar").value = p.percent || 0;
    $("progress-percent").textContent = (p.percent || 0) + "%";
    $("progress-paper").textContent = p.current_paper || (p.status === "idle" ? "选择学者并开始调查" : "");
    const statusLabel = {done:"已完成", running:"进行中", pending:"等待中"};
    $("stages").innerHTML = (p.stages || []).map((s) => `<div class="stage" data-state="${esc(s.status)}"><span>${esc(s.label)}</span><span class="chip">${statusLabel[s.status] || esc(s.status)}</span></div>`).join("");
    $("attention").classList.toggle("hidden", !(p.failures || []).length);
    $("failures").innerHTML = (p.failures || []).map((f) => `<p class="fail">${esc(f.paper)}<br>${esc(f.reason)} ${f.retryable ? "<button data-retry='1'>重试</button>" : ""}</p>`).join("");
  }

  function renderStats() {
    const c = state.data.coverage || {};
    $("results-scholar").textContent = state.data.scholar.name;
    const origin = state.data.origin;
    $("origin").textContent = origin?.provider ? [
      origin.provider === "openalex" ? "OpenAlex" : "Semantic Scholar",
      ({recent_public_metadata:"复用公开候选数据",offline_replay:"离线重算",online:"在线检索"})[origin.mode],
      origin.fetched_at && new Date(origin.fetched_at).toLocaleString("zh-CN")
    ].filter(Boolean).join(" · ") : "";
    $("results-meta").textContent = state.data.scholar.institution + " · " + state.data.representatives.length + " 篇代表作";
    const current = uniquePairs(pairs());
    const occurrences = current.flatMap(visibleOccurrences);
    const items = [
      ["候选论文", c.candidate_papers],
      ["完成定位", c.located_papers],
      ["有效引用语境", c.valid_occurrences],
      ["隔离记录", c.isolated_occurrences],
      ["当前筛选 · 引用处 / 论文对", occurrences.length + " / " + current.length]
    ];
    $("stats").innerHTML = items.map(([k,v]) => '<div class="stat"><span class="muted small">' + k + '</span><b>' + esc(v ?? "—") + '</b></div>').join("");
    $("funnel").textContent = "已取得全文 " + (c.fulltext_papers ?? "—") +
      " 篇 · 公开自动 / 授权补充论文对 " + (c.public_auto_pairs ?? 0) + " / " + (c.authorized_supplement_pairs ?? 0) +
      " · 自动 / 人工辅助身份 " + (c.public_auto_identities ?? 0) + " / " + (c.human_assisted_identities ?? 0);
  }

  function setListMode(enabled) {
    $("paper-list").classList.toggle("hidden", !enabled);
    $("graph-layout").classList.toggle("hidden", enabled);
    $("toggle-list").setAttribute("aria-pressed", String(enabled));
    $("toggle-list").textContent = enabled ? "返回图谱 ↗" : "查看论文列表 ↗";
    if (!enabled) drawSoon();
    if (enabled && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      $("paper-list").querySelectorAll("tbody tr:nth-child(-n+12)").forEach((row,i)=>
        row.animate([{opacity:0,translate:"-14px 0"},{}],{duration:340,delay:i*32,fill:"backwards",easing:"ease-out"}));
    }
  }

  function openEvidence(pair, index, fromSidebar = false) {
    state.readTop = window.scrollY;
    state.pair = pair;
    state.occ = index;
    state.evidenceFromSidebar = fromSidebar;
    renderEvidence();
    show("evidence");
  }

  function renderList() {
    const rows = uniquePairs(pairs());
    $("paper-list").innerHTML = rows.length ? '<table><thead><tr><th scope="col">引用论文 × 代表作</th><th scope="col">引用处</th><th scope="col">用途</th><th scope="col">情感</th><th scope="col">影响</th><th scope="col">操作</th></tr></thead><tbody>' +
      rows.map((pair, i) => {
        const occ = visibleOccurrences(pair);
        const labels = (fn) => occ.map(fn).join(" / ");
        return '<tr><td><b>' + esc(pair.citing_title) + '</b><br><span class="muted small">→ ' + esc(pair.target_title) + '</span></td><td>' + occ.length +
          '</td><td>' + esc(labels(selectedUsage)) + '</td><td>' + esc(labels(item => MOOD[item.sentiment] || "未知")) +
          '</td><td>' + esc(labels(item => item.isolated ? "隔离" : outcomes[item.impact] || "未知")) +
          '</td><td><button class="text-button" data-row="' + i + '">查看证据 ↗</button></td></tr>';
      }).join("") + '</tbody></table>' : '<p class="muted">当前筛选下没有论文对。</p>';
  }

  function renderDist() {
    const occ = uniquePairs(pairs()).flatMap(visibleOccurrences);
    const valid = occ.filter(item => !item.isolated);
    const usage = {}, mood = {};
    valid.forEach((item) => {
      (item.usage || []).forEach((u) => usage[u] = (usage[u] || 0) + 1);
      mood[item.sentiment] = (mood[item.sentiment] || 0) + 1;
    });
    const distribution = (title, labels, counts) => "<b>" + title + "</b>" +
      Object.entries(labels).map(([key, label]) => '<div class="distribution"><span>' + label +
        '</span><progress aria-label="' + label + '" value="' + (counts[key] || 0) + '" max="' + (valid.length || 1) +
        '"></progress><span>' + (counts[key] || 0) + '</span></div>').join("");
    $("usage-dist").innerHTML = distribution("用途分布 · 可多标签", USAGE, usage);
    $("mood-dist").innerHTML = distribution("情感分布 · 按有效引用处", MOOD, mood);
    $("filter-count").textContent = "当前筛选：" + uniquePairs(pairs()).length + " 组论文对 · " +
      valid.length + " 处有效语境 · " + (occ.length - valid.length) + " 处隔离记录";
  }

  function buildGraph() {
    const rows = uniquePairs(pairs());
    const works = state.data.representatives;
    const nodes = [{id:"scholar", title:state.data.scholar.name, kind:"scholar", x:-385, y:0}];
    const edges = [];
    const columns = rows.length > 14 ? 3 : rows.length > 5 ? 2 : 1;
    const byWork = works.map(work => rows.filter(pair => pair.target_id === work.id));
    const bandHeights = byWork.map(group => Math.max(100, Math.ceil(group.length / columns) * 54));
    let bandTop = -bandHeights.reduce((sum, height) => sum + height, 0) / 2;
    state.labelGap = columns === 3 ? 158 : 190;
    works.forEach((work, index) => {
      const height = bandHeights[index];
      const middle = bandTop + height / 2;
      nodes.push({id:work.id, title:work.title, kind:"work", x:-170, y:middle});
      edges.push({a:"scholar", b:work.id, kind:"authorship"});
      const group = byWork[index];
      group.forEach((pair, i) => {
        const id = "pair:" + pair.citing_id + "×" + pair.target_id;
        const column = i % columns;
        const row = Math.floor(i / columns);
        const nRows = Math.ceil(group.length / columns);
        nodes.push({id, title:pair.citing_title, kind:pair.impact === "confirmed" ? "hit" : "cite",
          x: columns === 1 ? 225 : 10 + 175 * column,
          y: middle + (row - (nRows - 1) / 2) * 54, pair});
        edges.push({a:work.id, b:id, kind:"citation"});
      });
      bandTop += height;
    });
    const people = new Map();
    (state.data.authors || []).forEach((author) => {
      const papers = nodes.filter(node => node.pair?.citing_id === author.work);
      if (!papers.length) return;
      const key = author.identity_key || author.id || author.name;
      let node = people.get(key);
      if (!node) {
        const id = "identity:" + key;
        node = {id, title:author.name, kind:"identity", x:papers[0].x + 64, y:papers[0].y + 19 + people.size * 5, author, records:[]};
        nodes.push(node);
        people.set(key, node);
      }
      node.records.push({author, paper:papers[0].title});
      for (const work of papers) edges.push({a:work.id, b:node.id, kind:"identity"});
    });
    state.nodes = nodes;
    state.edges = edges;
    state.edgeStart = performance.now();
    state.nodeIndex = new Map(nodes.map(node => [node.id, node]));
    state.selected = nodes.find(node => node.id === state.selected?.id) ||
      nodes.find(node => (node.title || "").includes("DimeRec")) || nodes.find(node => node.pair) || null;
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
      const history = node.records.map(({author, paper}) =>
        "<h3>" + esc(paper) + "</h3><p>" + esc(author.detail) + "</p>" +
        (author.source ? link(author.source, "核对身份来源 ↗") : "")).join("");
      box.innerHTML = "<h2>" + esc(node.title) + "</h2>" + history + '<p class="muted">署名表明参与撰写，评价归属以正文为准。</p>';
      return;
    }
    const pair = node.pair;
    const occ = visibleOccurrences(pair);
    box.innerHTML = '<p class="muted small">选中的论文</p><h2>' + esc(pair.citing_title) +
      '</h2><span class="chip">' + occ.length + ' 处语境 · 1 组引用关系</span><p class="muted small">引用代表作</p><p>' +
      esc(pair.target_title) + '</p>' + occ.map((item, i) =>
        '<div class="occurrence-row"><button data-occ="' + i + '">' + esc(pageLabel(item)) +
        ' ↗</button>' + esc(selectedUsage(item) + " · " + (MOOD[item.sentiment] || "未知")) +
        (item.isolated ? ' · 已隔离' : '') + '</div>').join("") +
      '<p><button class="primary" id="open-evidence">核对原文证据 ↗</button> <button id="open-drawer">快速查看</button></p>';
  }

  function tableHtml(table) {
    if (!table?.rows?.length) return "";
    const [header, ...rows] = table.rows;
    return '<div class="table-scroll"><table><caption>' + esc(table.caption || '原文表格') + '</caption><thead><tr>' + header.map(cell => '<th scope="col">' + esc(cell) + '</th>').join("") +
      '</tr></thead><tbody>' + rows.map(row => '<tr>' + row.map(cell => '<td>' + esc(cell) + '</td>').join("") + '</tr>').join("") + '</tbody></table></div>';
  }

  function link(url, label) {
    return /^https?:\/\//i.test(url || "") ?
      '<a href="' + esc(url) + '" target="_blank" rel="noreferrer">' + esc(label) + '</a>' : esc(label);
  }

  function paperCitation(paper, fallback) {
    const entry = paper || {};
    const authors = entry.authors || [];
    const byline = authors.length > 3 ? authors[0] + " 等" : authors.join("、");
    const label = [byline, entry.year, entry.title || fallback].filter(Boolean).join(" · ");
    return link(entry.url, label);
  }

  function renderReferences() {
    const refs = new Map();
    for (const work of state.data.representatives) refs.set(work.id, [work.paper, work.title]);
    for (const pair of uniquePairs(pairs())) {
      refs.set(pair.target_id, [pair.target_paper, pair.target_title]);
      if (visibleOccurrences(pair).some(item => !item.authorized)) refs.set(pair.citing_id, [pair.citing_paper, pair.citing_title]);
    }
    $("references").innerHTML = [...refs.values()].map(([paper,title]) => "<li>" + paperCitation(paper,title) + "</li>").join("");
  }

  function evidenceHtml(pair, occ) {
    if (!occ) return "<p>没有可展示的证据。</p>";
    const review = (occ.review || []).map(r => '<li>' + esc(r.action) + '</li>').join("");
    const sourcePage = occ.source_page ?? occ.page;
    const url = occ.source || "";
    const pdfLink = /(?:\.pdf(?:$|[?#])|\/pdf\/)/i.test(url) && !url.includes("#") && Number.isInteger(sourcePage) ?
      url + "#page=" + sourcePage : url;
    const source = /^https?:\/\//i.test(url) ? link(pdfLink, "核对原文 ↗") : "";
    const references = '<div class="source-citations"><p>引用论文<br>' + paperCitation(pair.citing_paper, pair.citing_title) + '</p>' +
      '<p>被引代表作<br>' + paperCitation(pair.target_paper, pair.target_title) + '</p></div>';
    return '<div class="evidence-content"><article class="document"><div class="row muted small"><span>' +
      esc(venue(occ)) + '</span><span>页码 ' + esc(occ.page ?? "未知") +
      (occ.page_end && occ.page_end !== occ.page ? '–' + esc(occ.page_end) : '') + '</span></div><h2>' +
      esc(pair.citing_title) + '</h2><p class="muted">' + esc([occ.section || "章节未知", occ.version].filter(Boolean).join(" · ")) +
      '</p>' +
      (occ.quote ? '<blockquote><mark>' + esc(occ.quote) + '</mark></blockquote>' : '<p>此处没有保存原句。</p>') +
      tableHtml(occ.table) + (source ? "<p>" + source + "</p>" : "") + references + '</article><aside><h2>判断依据</h2><span class="chip">' +
      esc(selectedUsage(occ)) + ' · ' + esc(MOOD[occ.sentiment] || "未知") + '</span>' +
      (occ.rationale ? '<div class="reason"><p>' + esc(occ.rationale) + '</p></div>' : '') +
      '<div class="reason"><h3>影响 · ' + esc(outcomes[occ.impact] || "未知") + '</h3></div>' +
      (review ? '<details class="reason"><summary>回查记录</summary><ol>' + review + '</ol></details>' : '') +
      (occ.scope === "shared_group" || occ.isolated || occ.extent === "component" || occ.impact === "unknown" ?
        '<div class="reason"><h3>证据范围</h3><p>' + esc(occ.isolated ? "引用归属待核" : [
          occ.scope === "shared_group" ? "并列引用" : "",
          occ.extent === "component" && occ.usage.includes("method_adoption") ? "采用了局部组件" : "",
          occ.impact === "unknown" ? (occ.unknown_reason || "现有证据不足") : ""
        ].filter(Boolean).join(" · ")) + '</p></div>' : '') +
      '</aside></div>';
  }

  function evidenceOccurrences(pair) {
    if (!state.evidenceFromSidebar) return pair.occurrences.filter(item => state.filters.isolated || !item.isolated || pair.occurrences.every(row => row.isolated));
    return visibleOccurrences(pair);
  }

  function renderEvidence() {
    const pair = state.pair || uniquePairs(pairs()).find(item => item.citing_title.includes("DimeRec")) || pairs()[0];
    if (!pair) {
      $("occ-switch").textContent = "";
      $("evidence-meta").textContent = "";
      $("evidence-body").textContent = "没有可展示的证据。";
      return;
    }
    state.pair = pair;
    const occ = evidenceOccurrences(pair);
    state.occ = Math.max(0, Math.min(state.occ, occ.length - 1));
    $("evidence-meta").textContent = pair.citing_title + " → " + pair.target_title + " · " + occ.length + " 处引用";
    $("occ-switch").innerHTML = occ.map((item, i) => '<button data-switch="' + i + '" aria-pressed="' +
      (i === state.occ) + '"><span>' + esc(pageLabel(item)) + '</span>' + esc(selectedUsage(item)) + '</button>').join("");
    $("evidence-body").innerHTML = evidenceHtml(pair, occ[state.occ]);
    $("print-evidence").innerHTML = '<h2>全部引用位置</h2>' + occ.map(item => evidenceHtml(pair,item)).join("<hr>");
    $("drawer-body").innerHTML = evidenceHtml(pair, occ[state.occ]);
  }

  function baseScale(w, h) {
    const height = 100 + 2 * Math.max(0, ...state.nodes.map(node => Math.abs(node.y)));
    return Math.min(w / 1030, h / height, 1.12);
  }

  function project(node, w, h) {
    const scale = baseScale(w, h) * state.zoom;
    return {x: w * .53 + state.ox + node.x * scale, y: h/2 + state.oy + node.y * scale};
  }

  function fitLabel(ctx, text, maxWidth) {
    const value = text || "";
    if (ctx.measureText(value).width <= maxWidth) return value;
    let out = value;
    while (out.length > 1 && ctx.measureText(out + "…").width > maxWidth) out = out.slice(0, -1);
    return out + "…";
  }

  function draw() {
    state.frame = 0;
    const canvas = $("graph");
    if (!canvas.clientWidth || state.page !== "results") return;
    const ctx = canvas.getContext("2d");
    const w = canvas.clientWidth, h = canvas.clientHeight;
    const dpi = Math.min(window.devicePixelRatio || 1, 2);
    if (canvas.width !== Math.round(w * dpi) || canvas.height !== Math.round(h * dpi)) {
      canvas.width = Math.round(w * dpi); canvas.height = Math.round(h * dpi);
    }
    ctx.setTransform(dpi,0,0,dpi,0,0);
    ctx.clearRect(0,0,w,h);
    const theme = getComputedStyle(document.documentElement);
    const color = name => theme.getPropertyValue(name).trim();
    const gradient = ctx.createRadialGradient(w*.52,h*.47,10,w*.52,h*.47,w*.54);
    gradient.addColorStop(0,color("--soft")); gradient.addColorStop(1,color("--panel"));
    ctx.fillStyle = gradient; ctx.fillRect(0,0,w,h);
    const now = performance.now();
    const time = state.paused ? 0 : now / 1100;
    state.ripples = state.paused ? [] : state.ripples.filter(ripple => now - ripple.time < 850);
    for (const ripple of state.ripples) {
      const progress = (now - ripple.time) / 850;
      const radius = 10 + 105 * (1 - Math.pow(1 - progress, 2));
      ctx.save();
      ctx.strokeStyle = color("--accent");
      ctx.setLineDash([1, 4]);
      ctx.globalAlpha = .42 * Math.pow(1 - progress, 1.4);
      ctx.beginPath();
      ctx.arc(ripple.x, ripple.y, radius, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();
    }
    const projected = new Map(state.nodes.map((node, i) => {
      const point = project(node,w,h);
      if (!state.paused && node.pair && state.drag !== node) point.y += Math.sin(time + i) * 2;
      return [node.id,point];
    }));
    const focus = state.hover || state.selected;
    const active = new Set(focus ? [focus.id] : []);
    for (const edge of state.edges) {
      const a = projected.get(edge.a), b = projected.get(edge.b);
      const related = focus && (edge.a === focus.id || edge.b === focus.id);
      if (related) { active.add(edge.a); active.add(edge.b); }
      ctx.beginPath();
      ctx.moveTo(a.x,a.y);
      const bend = (b.x - a.x) * .47;
      ctx.bezierCurveTo(a.x+bend,a.y,b.x-bend,b.y,b.x,b.y);
      ctx.setLineDash(edge.kind === "citation" ? [] : edge.kind === "identity" ? [2,3] : [6,5]);
      ctx.strokeStyle = related ? color("--accent") : color("--line");
      ctx.lineWidth = related ? 1.45 : 1;
      const along = Math.min(1, (now - state.edgeStart) / 740);
      if (!state.paused && along < 1) ctx.globalAlpha = .15 + along * .85;
      ctx.stroke();
      ctx.globalAlpha = 1;
      if (related && !state.paused) {
        // Follow the same cubic curve as the selected edge.
        const t = (now / 2300 + Math.abs(b.y) * .003) % 1;
        const u = 1-t;
        const s = t*t*(3-2*t);
        const x = a.x + (b.x-a.x)*s + 3*u*t*(u-t)*bend;
        const y = a.y + (b.y-a.y)*s;
        ctx.beginPath(); ctx.arc(x,y,2.5,0,Math.PI*2);
        ctx.fillStyle = color("--accent"); ctx.fill();
      }
    }
    ctx.setLineDash([]);
    const many = state.nodes.length > 18;
    const maxWidth = Math.min(185, state.labelGap * baseScale(w,h) * state.zoom - 8);
    for (const node of state.nodes) {
      const p = projected.get(node.id);
      const selected = node === state.selected;
      const major = node.kind === "scholar" || node.kind === "work";
      const radius = selected ? 12 : major ? 9 : node.kind === "identity" ? 5 : 4;
      if (selected) {
        ctx.beginPath(); ctx.arc(p.x,p.y,19,0,Math.PI*2);
        ctx.fillStyle=color("--soft"); ctx.fill(); ctx.strokeStyle=color("--line"); ctx.stroke();
      }
      ctx.beginPath(); ctx.arc(p.x,p.y,radius,0,Math.PI*2);
      ctx.fillStyle = selected ? color("--soft") : major ? color("--panel") : color("--accent");
      ctx.fill(); ctx.strokeStyle=color("--accent"); ctx.lineWidth=selected ? 2 : 1; ctx.stroke();
      if (maxWidth < 44 || (many && !major && !active.has(node.id) && state.zoom < 1.35)) continue;
      ctx.font = (selected ? "600 " : "") + "12px Segoe UI, sans-serif";
      ctx.textAlign = "center";
      const text = fitLabel(ctx,node.title,maxWidth);
      const tw = ctx.measureText(text).width;
      ctx.fillStyle = color("--panel");
      ctx.fillRect(p.x - tw/2 - 4,p.y + radius + 4,tw + 8,16);
      ctx.fillStyle = color("--ink"); ctx.fillText(text,p.x,p.y + radius + 16);
    }
    if (!state.paused && state.graphVisible && !document.hidden) drawSoon();
  }

  function drawSoon() {
    if (!state.frame) state.frame = requestAnimationFrame(draw);
  }

  function hit(ev) {
    const canvas = $("graph");
    const rect = canvas.getBoundingClientRect();
    const x = ev.clientX - rect.left, y = ev.clientY - rect.top;
    return [...state.nodes].reverse().find((node) => {
      const p = project(node, canvas.clientWidth, canvas.clientHeight);
      const onNode = Math.hypot(p.x - x, p.y - y) < 16;
      const onLabel = Math.abs(x - p.x) < Math.min(94, state.labelGap * baseScale(canvas.clientWidth, canvas.clientHeight) * state.zoom / 2) && y >= p.y + 8 && y <= p.y + 32;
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
      $("notice").textContent = state.data.notice || "离线调查报告";
      return;
    }
    const params = new URLSearchParams(location.search);
    let reportUnavailable = false;
    if (params.get("run") === "1") {
      try {
        const mapped = await readJson("run/dashboard.json");
        if (mapped && mapped.pairs) {
          state.data = mapped;
          $("notice").textContent = "调查报告";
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
        $("notice").textContent = "调查报告";
        return;
      } catch (err) {
        reportUnavailable = true;
      }
    }
    state.data = await fetch("demo.json").then((r) => r.json());
    $("notice").textContent = reportUnavailable ? "报告暂不可用 · 正在浏览公开案例" : state.data.notice;
  }

  function fromRun(claims, summary, selection, titles, cases, people, supplemental) {
    const groups = new Map();
    const reviewLabels = {table_binding:"核对表格中的研究与文献编号", search:"查阅补充文献", focused_review:"复核具体贡献与来源", attribution_review:"核对评价对象及转折", review_rejected:"复核证据未通过原文校验", review:"复核引用语境", speaker_check:"核对评价对象", repair:"校准原文位置"};
    claims.forEach((claim) => {
      const key = claim.citing + "×" + claim.target;
      const caseRow = cases[claim.evidence_id] || {};
      const isolated = claim.stop === "link_conflict";
      if (!groups.has(key)) groups.set(key, {citing_id: claim.citing, citing_title: claim.paper, target_id: claim.target, target_title: titles[claim.target] || claim.target, relation:"citation", impact: claim.impact, occurrences: []});
      const reviewSource = caseRow.trace || caseRow.actions || claim.steps || [];
      groups.get(key).occurrences.push({
        id: claim.evidence_id, section: claim.section || (claim.location || {}).section, page: (claim.location || {}).page_start,
        page_end: (claim.location || {}).page_end, paragraph_id: (claim.location || {}).paragraph_id,
        usage: claim.labels || [], sentiment: claim.sentiment, impact: claim.impact, scope: claim.scope,
        quote: ((claim.quotes || [])[0] || {}).quote || "", source: claim.source || "",
        authorized: Boolean(claim.authorized || /^(local:|file:)/i.test(claim.source || "") || (claim.source || "").includes("authorized")),
        rationale: caseRow.rationale || claim.rationale || claim.reason || "", limitations: claim.limitations || "",
        table: tableView(claim.table_rows || []), isolated,
        review: reviewSource.map(step => reviewLabels[typeof step === "string" ? step : step.action]).filter(Boolean).map(action => ({action})),
        unknown_reason: claim.impact === "unknown" ? (claim.limitations || "影响未知") : ""
      });
    });
    const pairs = [...groups.values()].map((pair) => Object.assign(pair, {impact: pairImpact(pair.occurrences)}));
    const authors = [];
    (people || []).forEach((person) => {
      if (person.status !== "verified" || !pairs.some((p) => p.citing_id === person.work && p.occurrences.some((o) => !o.isolated))) return;
      const e = person.evidence || {}, source = (e.source || {}).url || person.source || "";
      const when = {before_publication: "发文前已获评", after_publication: "发文后获评", same_year: "同年，先后待核", unknown: "获评年份未核实"};
      const detail = [e.title, e.affiliation, e.year && (e.year+" 年获评"), person.paper_year && ("论文 "+person.paper_year), when[person.timing], e.quote].filter(Boolean).join(" · ");
      authors.push({id: person.id || person.name, identity_key: person.identity_key, timing: person.timing || "unknown", name: person.name, work: person.work, kind: "identity",
        source: /^https:\/\//.test(source) ? source : "", detail: detail || "公开来源已核验"});
    });
    (supplemental || []).forEach((record) => {
      if (record.status === "corroborated") {
        const entry = record.entry || {};
        authors.push({id: entry.author_id, name: entry.name_local, work: entry.work, kind: "identity", human_assisted:true, detail: "辅助核验 · " + (entry.title || "")});
      }
    });
    const valid = summary.valid == null ? claims.filter((claim) => claim.stop !== "link_conflict").length : summary.valid;
    const isolated = summary.isolated == null ? claims.filter((claim) => claim.stop === "link_conflict").length : summary.isolated;
    const missing = (summary.coverage || {}).fulltext_missing;
    return {
      data_kind: "run", origin: selection?.origin,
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
        public_auto_identities: summary.verified_citing_authors ?? (summary.identity || {}).verified ?? 0
      },
      progress: {stage: "报告导出", percent: 100, current_paper: "已完成", stages: [{id:"report", label:"报告导出", status:"done"}], failures: []},
      authors,
      pairs
    };
  }

  function applyJob(job) {
    state.data.progress = {
      status: job.status,
      stage: job.stage || job.status,
      percent: job.percent || 0,
      current_paper: job.current_paper || job.scholar || "",
      stages: job.stages || [],
      failures: job.failures || (job.error ? [{paper: job.scholar, reason: job.error, retryable: true}] : [])
    };
    renderProgress();
    if (job.scholar) $("progress-meta").textContent = job.scholar + " · " + (job.institution || "");
  }

  async function pollJob() {
    if (location.protocol === "file:" || window.DASHBOARD_DATA) return;
    let job;
    try { job = await readJson("/api/status"); }
    catch (_) { $("notice").textContent = "连接已断开 · 正在尝试重新连接"; return; }
    if (!job || job.status === "idle") return;
    if (job.status === "running" && !state.poll) state.poll = setInterval(pollJob, 1500);
    applyJob(job);
    if (job.status === "done") {
      clearInterval(state.poll);
      state.poll = null;
      const mapped = await readJson("run/dashboard.json").catch(() => null);
      if (mapped) {
        state.data = mapped;
        state.pair = null;
        state.selected = null;
        state.occ = 0;
        state.filters = {work:"", usage:"", mood:"", impact:"", isolated:false, source:"", identity:""};
        for (const key of ["work", "usage", "mood", "impact", "source", "identity"]) $("filter-" + key).value = "";
        $("filter-isolated").checked = false;
        $("notice").textContent = "调查报告 · 已完成";
        window.atlasIntro(mapped,false);
        renderHome(); renderProgress(); refreshResults(); renderEvidence();
        show("results");
      } else {
        $("notice").textContent = "调查已完成，暂时无法读取结果。请刷新页面后重试。";
      }
    }
    if (job.status === "failed") {
      clearInterval(state.poll);
      state.poll = null;
    }
  }

  async function startInvestigation() {
    if (!window.prepareOnlineInvestigation || !await window.prepareOnlineInvestigation()) return;
    const payload = {
      scholar: $("scholar").value.trim(),
      institution: $("institution").value.trim(),
      fresh_discovery: $("fresh-discovery").checked,
      homepage: ($("homepage") && $("homepage").value.trim()) || ""
    };
    try {
      const response = await fetch("/api/investigate", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)});
      const job = await response.json();
      if (!response.ok) {
        window.showConnectionSetup(job.error || "调查服务不可用，请检查配置。");
        return;
      }
      show("progress");
      applyJob(job);
      if (state.poll) clearInterval(state.poll);
      state.poll = setInterval(pollJob, 1500);
    } catch (err) {
      window.showConnectionSetup("连接本机调查服务失败，请检查服务后重试。");
    }
  }

  function download(content, type, name) {
    const url = URL.createObjectURL(new Blob([content], {type}));
    const link = document.createElement("a");
    link.href = url; link.download = name; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function publicReport() {
    const source = state.data;
    const pairs = (source.pairs || []).map(pair => ({
      ...pair, occurrences: pair.occurrences.filter(item => !item.authorized).map(item => {
        const {limitations, quote_check, context_id, sha256, stop, section_kind, paragraph_id, ...display} = item;
        return display;
      })
    })).filter(pair => pair.occurrences.length).map(pair => ({...pair, impact:pairImpact(pair.occurrences)}));
    const occ = pairs.flatMap(pair => pair.occurrences);
    const publicWorks = new Set(pairs.filter(p => p.occurrences.some(o => !o.isolated)).map(p => p.citing_id));
    const authors = (source.authors || []).filter(a => !a.human_assisted && publicWorks.has(a.work));
    return {...source, notice:source.data_kind === "sample" ? source.notice : "离线调查报告", pairs, authors,
      progress:{stage:"离线报告", percent:100, stages:[], failures:[]},
      coverage:{...source.coverage, unique_pairs:pairs.length, public_auto_pairs:pairs.length,
        authorized_supplement_pairs:0, human_assisted_identities:0,
        public_auto_identities:new Set(authors.map(a => a.identity_key || a.id || a.name)).size,
        citation_occurrences:occ.length, valid_occurrences:occ.filter(item => !item.isolated).length,
        isolated_occurrences:occ.filter(item => item.isolated).length}};
  }

  function updateExport() {
    $("export-manifest").disabled = !state.data.reproduction;
    $("export").disabled = Boolean(window.DASHBOARD_DATA);
    $("export-message").textContent = state.data.reproduction ? "" : "此报告暂无运行清单。";
  }

  async function exportStandalone() {
    const assets = ["styles.css", "galaxy.js", "motion.js", "app.js", "index.html"];
    const [css, galaxy, motion, script, template] = await Promise.all(assets.map(url => fetch(url).then(response => {
      if (!response.ok) throw new Error("asset unavailable");
      return response.text();
    })));
    const data = JSON.stringify(publicReport()).replace(/</g,"\\u003c");
    const doc = new DOMParser().parseFromString(template,"text/html");
    doc.querySelectorAll("[data-open-setup],#connection-panel").forEach(node => node.remove());
    const setup = doc.querySelector("#page-setup");
    setup.hidden = true;
    setup.innerHTML = '<span id="setup-scholar"></span><input id="homepage" type="hidden"><button id="start" disabled hidden>离线报告</button>';
    const offlineNotice = "此报告可离线查阅。";
    doc.querySelector("#notice").textContent = offlineNotice;
    const sheet = doc.createElement("style");
    sheet.textContent = css;
    doc.querySelector("link[rel=stylesheet]").replaceWith(sheet);
    doc.querySelectorAll("script:not(#initial-theme)").forEach(node => node.remove());
    const inline = doc.createElement("script");
    inline.textContent = "window.DASHBOARD_DATA=" + data + ";\n" + galaxy + "\n" + motion + "\n" + script;
    doc.body.append(inline);
    download("<!doctype html>\n" + doc.documentElement.outerHTML,"text/html","dashboard-export.html");
  }

  function bind() {
    document.querySelectorAll("[data-page]").forEach(btn => btn.onclick = () => show(btn.dataset.page));
    document.querySelectorAll("[data-goto]").forEach(btn => btn.onclick = () => show(btn.dataset.goto));
    window.openConnectionPage = () => show("setup");
    $("browse-demo").onclick = () => show("results");
    $("start").onclick = () => startInvestigation();
    $("theme").onclick = event => {
      window.switchDashboardTheme(event.currentTarget);
      if (state.paused) drawSoon();
    };
    new MutationObserver(drawSoon).observe(document.documentElement, {
      attributes:true, attributeFilter:["data-theme"]
    });
    function setMotionPaused(paused) {
      state.paused = paused;
      document.documentElement.dataset.motion = motionPreference.matches ? "reduce" : "full";
      $("pause").textContent = state.paused ? "继续" : "暂停";
      $("pause").setAttribute("aria-pressed", String(state.paused));
      drawSoon();
    }
    $("pause").onclick = () => setMotionPaused(!state.paused);
    function zoomBy(factor) {
      state.zoom = Math.min(3, Math.max(.5, state.zoom * factor));
      drawSoon();
    }
    $("zoom-in").onclick = () => zoomBy(1.22);
    $("zoom-out").onclick = () => zoomBy(1/1.22);
    $("reset").onclick = () => { state.zoom = 1; state.ox = 0; state.oy = 0; buildGraph(); drawSoon(); };
    $("toggle-list").onclick = () => setListMode($("paper-list").classList.contains("hidden"));
    $("export").onclick = () => exportStandalone().catch(() => { $("export-message").textContent = "无法读取导出模板，请重新打开本机页面再试。"; });
    $("export-manifest").onclick = () => {
      if (state.data.reproduction) download(JSON.stringify(state.data.reproduction,null,2),"application/json","investigation-manifest.json");
    };
    $("print-report").onclick = () => {
      const report = publicReport();
      $("print-report-content").innerHTML = '<h2>' + esc(report.scholar.name) + '</h2>' +
        report.pairs.map(pair => '<h2>' + esc(pair.citing_title) + '</h2>' +
          pair.occurrences.map(item => evidenceHtml(pair,item)).join("")).join("");
      window.print();
    };
    ["work","usage","mood","impact","isolated","source","identity"].forEach(key => {
      const field = $("filter-" + key);
      field.onchange = () => {
        state.filters[key] = field.type === "checkbox" ? field.checked : field.value;
        refreshResults();
      };
    });
    $("paper-list").onclick = (ev) => {
      const target = ev.target.closest("[data-row]");
      if (target) openEvidence(uniquePairs(pairs())[Number(target.dataset.row)],0,true);
    };
    $("sidebar").onclick = (ev) => {
      if (ev.target.dataset.occ) openEvidence(state.selected.pair,Number(ev.target.dataset.occ),true);
      if (ev.target.id === "open-evidence") openEvidence(state.selected.pair,0,true);
      if (ev.target.id === "open-drawer") {
        state.pair = state.selected.pair; state.occ = 0; state.evidenceFromSidebar = true;
        renderEvidence(); $("drawer").classList.remove("hidden");
      }
    };
    $("occ-switch").onclick = (ev) => {
      const target = ev.target.closest("[data-switch]");
      if (target) { state.occ = Number(target.dataset.switch); renderEvidence(); window.atlasReveal("quote"); }
    };
    $("back-graph").onclick = () => show("results");
    $("close-drawer").onclick = () => $("drawer").classList.add("hidden");
    $("failures").onclick = async (ev) => {
      if (!ev.target.dataset.retry) return;
      ev.target.textContent = "正在重试";
      try {
        const response = await fetch("/api/retry", {method: "POST"});
        const job = await response.json();
        if (!response.ok) { window.showConnectionSetup?.(job.error || "请检查连接后重试。"); return; }
        applyJob(job);
        if (state.poll) clearInterval(state.poll);
        state.poll = setInterval(pollJob, 1500);
      } catch (err) {
        ev.target.textContent = "重试失败";
      }
    };
    window.addEventListener("hashchange", () => {
      const page = (location.hash || "#home").slice(1);
      if (pages.includes(page) && page !== state.page) show(page);
    });
    const canvas = $("graph");
    canvas.onpointerdown = (ev) => { state.drag = hit(ev) || "pan"; state.last = ev; canvas.setPointerCapture(ev.pointerId); if (state.drag !== "pan") { state.selected = state.drag; renderSidebar(); } drawSoon(); };
    canvas.onpointermove = (ev) => {
      const node = hit(ev);
      if (node && node !== state.hover && !state.drag && !state.paused && ev.pointerType === "mouse") {
        const now = performance.now();
        if (!state.lastRipple || now - state.lastRipple > 120) {
          const point = project(node,canvas.clientWidth,canvas.clientHeight);
          state.ripples.push({...point,time:now});
          state.lastRipple = now;
        }
      }
      state.hover = node;
      canvas.title = state.hover ? state.hover.title : "";
      showTip(state.hover, ev);
      if (!state.drag) { drawSoon(); return; }
      const dx = ev.clientX - state.last.clientX, dy = ev.clientY - state.last.clientY;
      if (state.drag === "pan") { state.ox += dx; state.oy += dy; }
      else { const scale = baseScale(canvas.clientWidth, canvas.clientHeight) * state.zoom; state.drag.x += dx / scale; state.drag.y += dy / scale; }
      state.last = ev; if (state.paused) draw();
    };
    canvas.onpointerleave = () => { state.hover = null; showTip(null); drawSoon(); };
    canvas.onpointerup = canvas.onpointercancel = () => { state.drag = null; };
    canvas.onwheel = (ev) => { ev.preventDefault(); zoomBy(Math.exp(-ev.deltaY * 0.001)); };
    window.addEventListener("resize", drawSoon);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) drawSoon(); });
    const motionPreference = matchMedia("(prefers-reduced-motion: reduce)");
    // The preference can change while the initial report is loading.
    setMotionPaused(motionPreference.matches);
    motionPreference.addEventListener("change", event => setMotionPaused(event.matches));
    const canvasVisibility = new IntersectionObserver(([entry]) => {
      state.graphVisible = entry.isIntersecting;
      if (state.graphVisible) drawSoon();
    });
    canvasVisibility.observe(canvas);
    const reveal = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        reveal.unobserve(entry.target);
        if (!state.paused && !motionPreference.matches) entry.target.animate(
          [{opacity:.55,transform:"translateY(12px)"},{opacity:1,transform:"translateY(0)"}],
          {duration:350,easing:"cubic-bezier(.22,.61,.36,1)"}
        );
      }
    }, {threshold:.15});
    document.querySelectorAll(".home-bottom > div, .distribution-panel, .reference-list").forEach(node => reveal.observe(node));
    window.addEventListener("beforeprint", () => { document.querySelectorAll("details").forEach((d) => d.open = true); draw(); });
  }

  function refreshResults() {
    const select = $("filter-work");
    const works = state.data.representatives;
    const current = [...select.options].slice(1).map(option => option.value);
    if (current.length !== works.length || works.some((work, i) => work.id !== current[i])) {
      while (select.options.length > 1) select.remove(1);
      works.forEach(work => select.add(new Option(work.title, work.id)));
      select.value = state.filters.work || "";
    }
    renderStats(); renderDist(); renderList(); renderReferences(); buildGraph(); drawSoon();
  }

  loadData().then(() => {
    renderHome(); renderProgress(); refreshResults(); renderEvidence(); bind();
    $("pause").textContent = state.paused ? "继续" : "暂停";
    $("pause").setAttribute("aria-pressed", String(state.paused));
    const initial = (location.hash || "#home").slice(1);
    show(pages.includes(initial) ? initial : "home");
    if (state.paused) document.documentElement.setAttribute("data-motion", "reduce");
    window.atlasIntro(state.data, state.page === "home");
    pollJob();
  });
})();
