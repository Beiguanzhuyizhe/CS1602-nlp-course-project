(() => {
  const root = document.documentElement;
  const preference = matchMedia("(prefers-reduced-motion: reduce)");
  const motionAllowed = () => !preference.matches && root.dataset.motion !== "reduce";

  const system = matchMedia("(prefers-color-scheme: dark)");
  let themeTransition, manualTheme = false;
  const themeButton = document.getElementById("theme");
  themeButton?.setAttribute("aria-pressed", String(root.dataset.theme === "dark"));
  system.addEventListener("change", event => {
    if (manualTheme) return;
    root.dataset.theme = event.matches ? "dark" : "light";
    themeButton.setAttribute("aria-pressed", String(event.matches));
  });
  window.switchDashboardTheme = button => {
    manualTheme = true;
    themeTransition?.skipTransition();
    const next = root.dataset.theme === "dark" ? "light" : "dark";
    const apply = () => {
      root.dataset.theme = next;
      button.setAttribute("aria-pressed", String(next === "dark"));
    };
    if (!motionAllowed() || !document.startViewTransition) {
      apply();
      return;
    }
    const rect = button.getBoundingClientRect();
    const x = rect.left + rect.width / 2;
    const y = rect.top + rect.height / 2;
    const radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    root.style.setProperty("--theme-position", x + "px " + y + "px");
    root.style.setProperty("--theme-radius", radius + "px");
    themeTransition = document.startViewTransition(apply);
    themeTransition.ready.catch(() => {});
  };

  const canvas = document.getElementById("ascii-whale");
  const orbit = canvas?.parentElement;
  const ctx = canvas?.getContext("2d");
  if (!ctx) return;

  // Paths are drawn in a 100 × 42 coordinate grid. Sampling the interior creates the glyphs.
  const bodyPath = new Path2D(
    "M3 21 C4 12 16 8 28 8 C45 7 61 11 72 16 Q79 19 84 18 L85 22 " +
    "Q77 25 69 26 Q54 32 35 32 Q19 35 9 28 Q3 26 3 21 Z"
  );
  const finPath = new Path2D("M35 26 Q41 26 49 27 Q47 34 36 39 Q30 39 33 34 Z");
  const flukePath = new Path2D(
    "M81 20 Q87 14 90 8 Q94 4 99 6 Q98 13 94 17 " +
    "Q97 16 100 18 Q96 24 91 25 Q86 25 81 23 Z"
  );
  const glyphs = "·.:=+*#";
  const samples = path => {
    const cells = [];
    for (let y = 4; y <= 41; y += 1.55) {
      for (let x = 3; x <= 100; x += 1.55) {
        if (!ctx.isPointInPath(path, x, y)) continue;
        const light = Math.max(0, 1 - Math.abs(y - 20) / 17);
        const grain = ((Math.sin(x * 64.7 + y * 28.1) + 1) / 2) * .28;
        cells.push({x, y, glyph: glyphs[Math.round((light * .72 + grain) * (glyphs.length - 1))]});
      }
    }
    return cells;
  };
  const body = samples(bodyPath);
  const fin = samples(finPath);
  const tail = samples(flukePath);
  const cards = [...orbit.querySelectorAll(".orbit-card")];

  let onScreen = false;
  let frame = 0;
  let last = 0;
  let elapsed = 0;
  let forceDraw = true;

  function render(time) {
    frame = 0;
    if (!onScreen || document.hidden) return;
    const active = motionAllowed();
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (!width || !height) return;
    if (active && !forceDraw && time - last < 38) {
      schedule();
      return;
    }

    elapsed += active && last ? Math.min(time - last, 65) : 0;
    last = time;
    forceDraw = false;
    const dpr = Math.min(devicePixelRatio || 1, 2);
    const pixelWidth = Math.round(width * dpr);
    const pixelHeight = Math.round(height * dpr);
    if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
      canvas.width = pixelWidth;
      canvas.height = pixelHeight;
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);

    const t = elapsed / 1000;
    const scale = Math.min(width * .0078, height * .018);
    const scrollDepth = active ? Math.max(-1, Math.min(1, (innerHeight * .48 - orbit.getBoundingClientRect().top) / innerHeight)) : 0;
    cards.forEach((card, i) => card.style.setProperty("--orbit-depth", scrollDepth * [20, -12, 28][i] + "px"));
    const x = (width - 100 * scale) / 2 + Math.sin(t / 4.2) * width * .085;
    const y = height * .45 - 20 * scale + Math.sin(t / 2.6) * 9 + scrollDepth * -16;
    ctx.translate(x, y);
    ctx.scale(scale, scale);
    ctx.fillStyle = getComputedStyle(root).getPropertyValue("--accent");
    ctx.font = "1.68px Consolas, monospace";
    ctx.textBaseline = "middle";
    ctx.textAlign = "center";

    const tailSwing = Math.sin(t * 2.1) * .21;
    const drawCells = (cells, alpha, angle = 0) => {
      ctx.globalAlpha = alpha;
      for (const cell of cells) {
        if (!angle) {
          ctx.fillText(cell.glyph, cell.x, cell.y);
        } else {
          const dx = cell.x - 82, dy = cell.y - 21;
          ctx.fillText(cell.glyph, 82 + dx * Math.cos(angle) - dy * Math.sin(angle),
            21 + dx * Math.sin(angle) + dy * Math.cos(angle));
        }
      }
    };
    drawCells(tail, .44, tailSwing);
    drawCells(fin, .32);
    drawCells(body, .64);
    ctx.globalAlpha = .9;
    ctx.fillText("●", 16, 19);
    ctx.globalAlpha = .25;
    for (let i = 0; i < 18; i++) {
      const drift = (i * 4.5 + t * 4) % 82;
      ctx.fillText(i % 4 === 0 ? ":" : "·", 73 + drift / 2, 18 + Math.sin(drift / 7 + t) * 4 + (i % 3) * 2);
    }
    if (active) schedule();
  }

  function schedule() {
    if (!frame && onScreen && !document.hidden) frame = requestAnimationFrame(render);
  }

  function redraw() {
    // Reset parallax even while the canvas is outside the viewport or a transition hides it.
    if (!motionAllowed()) cards.forEach(card => card.style.setProperty("--orbit-depth", "0px"));
    forceDraw = true;
    schedule();
  }

  const observer = new IntersectionObserver(([entry]) => {
    onScreen = entry.isIntersecting;
    last = 0;
    if (!onScreen) {
      cancelAnimationFrame(frame);
      frame = 0;
    } else {
      redraw();
    }
  });
  observer.observe(canvas);
  new ResizeObserver(redraw).observe(canvas);
  new MutationObserver(redraw).observe(root, {attributes:true, attributeFilter:["data-theme","data-motion"]});
  preference.addEventListener("change", event => {
    if (event.matches) root.dataset.motion = "reduce";
    redraw();
  });
  document.addEventListener("visibilitychange", () => { last = 0; redraw(); });
})();

(() => {
  const pref = matchMedia("(prefers-reduced-motion: reduce)");
  const byId = id => document.getElementById(id);
  const sequences = {
    home: ".hero h1,.hero-copy,.scholar-form,#browse-demo,.orbit-card",
    setup: "h1,.connection-row,.setup-grid aside,#connection-summary,#start",
    progress: "h1,.work-paper,.stage,#progress-paper",
    results: ".page-title,.stat,#funnel,.filters,#graph-layout,#sidebar",
    evidence: "h1,#evidence-meta,#occ-switch button,#evidence-body",
    export: "h1,.export-cards .card,aside .reason",
    quote: "#evidence-body"
  };
  const pop = "cubic-bezier(.19,1,.22,1)";
  const running = new WeakMap();
  function reveal(page) {
    if (pref.matches) return;
    const parent = byId("page-"+(page==="quote" ? "evidence" : page));
    parent.querySelectorAll(sequences[page]).forEach((item,i)=>{
      running.get(item)?.cancel();
      let start = {opacity:0, translate:"0 18px"};
      if(item.matches("h1,.page-title")) start={opacity:.4,clipPath:"inset(0 0 100% 0)",translate:"0 12px"};
      if(item.matches(".orbit-card,.export-cards .card")) start={opacity:0,transform:"perspective(700px) rotateX(-28deg) translateY(36px) scale(.95)"};
      if(item.matches(".stage,#sidebar,.connection-row,#occ-switch button")) start={opacity:0,translate:"-24px 0"};
      if(item.matches(".stat")) start={opacity:0,clipPath:"inset(0 0 90% 0)",translate:"0 24px"};
      if(page==="quote") start={opacity:.3,translate:"16px 0"};
      running.set(item,item.animate([start,{}],{duration:660,delay:Math.min(i,8)*55,easing:pop,fill:"backwards"}));
    });
    if(page==="results"){
      parent.querySelectorAll(".distribution progress").forEach((p,i)=>{
        p.animate([{scale:"0 1"},{scale:"1 1"}],{duration:720,delay:240+28*i,fill:"backwards",easing:pop});
      });
    }
  }
  window.atlasReveal = reveal;
  document.addEventListener("atlas-reveal",()=>reveal("home"));
  const orbit = document.querySelector(".hero-orbit");
  const cards = orbit.querySelectorAll(".orbit-card");
  function move(x,y) {
    cards.forEach((item,i)=>{
      const k = [14,-20,26][i];
      item.style.translate = x*k+"px "+y*k+"px";
    });
  }
  orbit.addEventListener("pointermove",e=>{
    if(pref.matches || e.pointerType!=="mouse") return;
    const rect=orbit.getBoundingClientRect();
    move((e.clientX-rect.left)/rect.width-.5,(e.clientY-rect.top)/rect.height-.5);
  });
  orbit.onpointerleave=()=>move(0,0);
  pref.addEventListener("change",()=>move(0,0));
  for (const id of ["deepseek-status","embedding-status","progress-paper","export-message","filter-count"]) {
    const item=byId(id);
    if (!item) continue;
    let previous=item.textContent;
    new MutationObserver(()=>{
      if(previous===item.textContent)return;
      previous=item.textContent;
      if(!pref.matches && item.getClientRects().length)
        item.animate([{opacity:.2,translate:"0 7px"},{opacity:1,translate:"0 0"}],{duration:360,easing:pop});
    }).observe(item,{childList:true,characterData:true,subtree:true});
  }
})();
