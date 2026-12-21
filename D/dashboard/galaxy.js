// Project a rotating spiral of dust behind the actual work → citing paper edges.
(() => {
  const pref = matchMedia("(prefers-reduced-motion: reduce)");
  const clamp = n => Math.max(0, Math.min(1, n));
  const ease = n => (n = clamp(n), n * n * (3 - 2 * n));
  const mix = (a,b,t) => a+(b-a)*t;
  const tau = Math.PI*2;
  const orbit = document.querySelector(".hero-orbit");
  const brand = document.querySelector(".brand");
  const stage = document.querySelector("#opening");
  const canvas = stage.querySelector("canvas");
  const ctx = canvas.getContext("2d");
  const label = stage.querySelector(".flyby");
  const root = document.documentElement;
  const main = document.querySelector("main");
  const duration = 5.2;
  const smooth = n => (n=clamp(n), n*n*n*(10+n*(-15+6*n)));
  const palettes = {
    light: {dust:"#286957",hot:"#b85723",line:"#669181",core:"#355e50",glow:"#91c6af55",warm:"#ee997955",mist:"#b8d8c636"},
    dark: {dust:"#a5e1d6",hot:"#ffc096",line:"#92c6ae",core:"#edfff7",glow:"#51b39877",warm:"#d5744480",mist:"#25544855"}
  };
  let clusters=[];
  let raf, origin, data, active = false, revealed = false, lastTitle;
  let seed = 1327;
  function rand() { seed = seed * 16807 % 2147483647; return seed/2147483647; }
  const dust = Array.from({length:3200}, (_,i) => {
    const r = .045 + Math.pow(rand(),1.5)*1.3;
    return {r,a:i%4*tau/4 + r*4.8 + (rand()-.5)*(.6+1.6*r),h:(rand()-.5)*(.08+.26*r),power:rand(),speed:rand()};
  });
  const stop = () => {
    if (!active) return;
    active = false;
    cancelAnimationFrame(raf);
    stage.hidden=true;
    main.inert=false;
    delete root.dataset.opening;
    root.style.removeProperty("--landing");
    root.style.removeProperty("--rings");
    canvas.width=1;
  };
  window.finishAtlasIntro=stop;
  function glow(x,y,r,c) {
    const g=ctx.createRadialGradient(x,y,0,x,y,r);
    g.addColorStop(0,c); g.addColorStop(1,c.slice(0,7)+"00");
    ctx.fillStyle=g;ctx.fillRect(x-r,y-r,r*2,r*2);
  }
  function dot(x,y,r,color) {
    ctx.fillStyle=color;ctx.beginPath();ctx.arc(x,y,r,0,tau);ctx.fill();
  }
  function paint(now) {
    if (!active) return;
    const t = (now-origin)/1000;
    if (t>=duration || pref.matches || document.hidden) return stop();
    const w=innerWidth,h=innerHeight,d=Math.min(devicePixelRatio,1.6);
    if (canvas.width!==Math.round(w*d)||canvas.height!==Math.round(h*d)) {
      canvas.width=Math.round(w*d);canvas.height=Math.round(h*d);
    }
    const compact=w<740;
    const palette=palettes[root.dataset.theme] || palettes.light;
    const dark=palette===palettes.dark;
    const burst=smooth(t/1.28);
    const close=smooth((t-3.02)/2.15);
    const landing=smooth((t-3.64)/1.37);
    const dest=orbit.getBoundingClientRect();
    // Fixed viewpoint for the paper titles, then a single, zero-velocity landing.
    const radius=Math.min(w*.55,h*.77);
    const targetRadius=Math.min(dest.width*.415,205);
    const base=mix(radius,targetRadius,close);
    const cx=mix(w*.5,dest.left+dest.width/2,close);
    const cy=mix(h*.48,dest.top+dest.height/2,close);
    const tilt=mix(-.32,0,close);
    const cs=Math.cos(tilt),sn=Math.sin(tilt);
    function project(r,a,y) {
      const z=r*Math.sin(a);
      const k=mix(1/(1.9-.79*z),1,close);
      const dx=r*Math.cos(a),dy=mix(.39,1,close)*z+y*(1-close);
      return [cx+(dx*cs-dy*sn)*base*k*burst,cy+(dx*sn+dy*cs)*base*k*burst,k];
    }
    ctx.setTransform(d,0,0,d,0,0);
    ctx.clearRect(0,0,w,h);
    ctx.globalAlpha=1-landing;
    glow(cx,cy,base*1.3,palette.mist);
    ctx.globalCompositeOperation=dark?"lighter":"source-over";
    const flash=Math.exp(-Math.pow((t-.62)/.36,2));
    const dustAlpha=1-smooth((t-3.68)/1.32);
    for (let i=0;i<dust.length;i++) {
      const s=dust[i];
      if(i%5===0) {
        ctx.fillStyle=palette.line;ctx.globalAlpha=dustAlpha*(.12+.24*s.speed);
        ctx.fillRect(s.power*w,s.speed*h,1,1);
        continue;
      }
      if (!burst || (compact && i%2)) continue;
      const a=s.a+t*(.13+.09/(.1+s.r));
      const [x,y,k]=project(s.r,a,s.h);
      if (x<0||x>w||y<0||y>h) continue;
      const size=Math.max(.65,k*(s.speed*2+.36));
      ctx.globalAlpha=dustAlpha*burst*(.16+.78*s.power)*Math.min(1,k*1.25);
      ctx.fillStyle=i%11?palette.dust:palette.hot;
      if(s.power>.98 && !compact) {
        ctx.font="11px monospace";ctx.fillText("·+*01"[i%5],x,y);
      } else ctx.fillRect(x,y,size,size);
    }
    const inner=Math.min(dest.width*.31,150)/targetRadius;
    for (let j=0;j<5;j++) {
      const r=mix(.37+j*.21,[inner*.7,inner*.7,inner,1,1][j],close);
      ctx.globalAlpha=burst*(j===2||j===3 ? .36*(1-landing) : .22*(1-close));
      ctx.beginPath();
      for(let n=0;n<=148;n++){
        const [x,y]=project(r,n*tau/148,0);
        if(n)ctx.lineTo(x,y);else ctx.moveTo(x,y);
      }
      ctx.strokeStyle=palette.line;ctx.lineWidth=.85;ctx.stroke();
    }
    if (t<1) {
      ctx.globalAlpha=1-ease((t-.32)/.6);
      ctx.fillStyle=palette.core;ctx.font="26px monospace";
      ctx.fillText("[",cx-28-100*burst,cy+8);
      ctx.fillText("]",cx+12+100*burst,cy+8);
    }
    const works=data.representatives.slice(0,2);
    const idx=t<2.31?0:Math.min(1,works.length-1);
    const lit=ease((t-.68)/.49)*(1-ease((t-3.36)/.55));
    works.forEach((work,j)=>{
      const [x,y]=project(.82,j*Math.PI+(t-2.31)*.19-.1,0);
      const selected=j===idx;
      const hue=selected?palette.hot:palette.dust;
      ctx.lineWidth=.85;ctx.strokeStyle=hue;
      ctx.globalAlpha=lit*.66;
      ctx.beginPath();ctx.moveTo(cx,cy);ctx.lineTo(x,y);ctx.stroke();
      const links=clusters[j];
      links.forEach((p,i)=>{
        const [px,py]=project(.65+.52*((i*17%31)/31),j*Math.PI+(t-2.31)*.19+.98*Math.sin(i*2.4),.26*Math.cos(i*3.3));
        ctx.globalAlpha=lit*(selected ? .24 : .12);
        ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(px,py);ctx.stroke();
        ctx.globalAlpha=lit*.9;dot(px,py,p.impact==="confirmed"?2.3:1.3,hue);
      });
      ctx.globalAlpha=lit;
      glow(x,y,selected?50:24,selected?palette.warm:palette.glow);
      dot(x,y,selected?5:3,hue);
      ctx.beginPath();ctx.arc(x,y,selected?12+1.5*Math.sin(t*3):9,0,tau);ctx.stroke();
      if(selected && !compact){
        ctx.fillStyle=hue; ctx.font="12px monospace";
        ctx.fillText("0"+(j+1)+" / "+(work.year||work.paper?.year||""),x+19,y-11);
      }
    });
    ctx.globalAlpha=dustAlpha;
    glow(cx,cy,24+flash*115+burst*50,palette.glow);
    glow(cx,cy,8+flash*35+burst*13,palette.glow);
    dot(cx,cy,2.4+flash*4,palette.core);
    ctx.globalCompositeOperation="source-over";
    ctx.globalAlpha=1;
    if(lastTitle!==idx){
      lastTitle=idx;
      const work=works[idx];
      label.querySelector("small").textContent=work?["0"+(idx+1),work.year||work.paper?.year,data.scholar.name].filter(Boolean).join("   /   "):"";
      label.querySelector("strong").textContent=work?.title||"";
    }
    const reveal=lit*(works.length>1?ease(Math.abs(t-2.31)/.27):1);
    label.style.opacity=reveal;
    label.style.transform="translateY("+((1-reveal)*18)+"px)";
    if (compact && h<440) label.style.maxWidth="76%";
    else label.style.maxWidth="";
    root.style.setProperty("--landing",landing);
    root.style.setProperty("--rings",landing);
    if (!revealed && t>=3.84) {
      revealed=true;
      main.inert=false;
      document.dispatchEvent(new Event("atlas-reveal"));
    }
    raf=requestAnimationFrame(paint);
  }
  function play() {
    if (!ctx || !data || active || pref.matches || document.hidden) return;
    window.scrollTo(0,0);
    lastTitle=-1;
    active=true;
    stage.hidden=false;
    revealed=false;
    root.dataset.opening="";
    main.inert=true;
    origin=performance.now();
    paint(origin);
  }
  window.atlasIntro=(report,autoplay)=>{
    data=report;
    clusters=report.representatives.slice(0,2).map(work=>
      report.pairs.filter(p=>p.target_id===work.id && p.occurrences.some(o=>!o.isolated))
    );
    if(autoplay)play();
  };
  brand.onclick=()=>{
    document.querySelector('[data-page="home"]').click();
    play();
  };
  // No overlay controls: real navigation and the theme switch remain live.
  document.addEventListener("pointerdown",e=>{
    if(active && !e.target.closest(".top")) stop();
  },true);
  window.addEventListener("wheel",stop,{passive:true});
  document.addEventListener("keydown",e=>{if(active && (e.key==="Escape"||e.key===" ")){e.preventDefault();stop();}});
  document.addEventListener("visibilitychange",()=>{if(document.hidden)stop();});
  window.addEventListener("beforeprint",stop);
  window.addEventListener("popstate",stop);
})();
