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
  const skip = stage.querySelector("button");
  const elements = [document.querySelector("header"),document.querySelector("main"),document.querySelector("#notice")];
  let clusters=[];
  let raf, origin, data, active = false, pointer = 0, fade = 0, lastTitle;
  let seed = 1327;
  function rand() { seed = seed * 16807 % 2147483647; return seed/2147483647; }
  const dust = Array.from({length:3200}, (_,i) => {
    const r = .045 + Math.pow(rand(),1.5)*1.3;
    return {r,a:i%4*tau/4 + r*4.8 + (rand()-.5)*(.6+1.6*r),h:(rand()-.5)*(.08+.26*r),power:rand(),speed:rand()};
  });
  const stop = () => {
    if (!active) return;
    active = false;
    const restoreFocus=stage.contains(document.activeElement);
    cancelAnimationFrame(raf);
    stage.hidden = true;
    for (const el of elements) el.inert = false;
    if (restoreFocus) brand.focus({preventScroll:true});
    canvas.width = 1;
    document.dispatchEvent(new Event("atlas-ready"));
  };
  function glow(x,y,r,c) {
    const g=ctx.createRadialGradient(x,y,0,x,y,r);
    g.addColorStop(0,c); g.addColorStop(1,"transparent");
    ctx.fillStyle=g;ctx.fillRect(x-r,y-r,r*2,r*2);
  }
  function dot(x,y,r,color) {
    ctx.fillStyle=color;ctx.beginPath();ctx.arc(x,y,r,0,tau);ctx.fill();
  }
  function paint(now) {
    if (!active) return;
    const t = (now-origin)/1000;
    if (t>=5.4 || pref.matches || document.hidden) return stop();
    const w=innerWidth,h=innerHeight,d=Math.min(devicePixelRatio,1.6);
    if (canvas.width!==Math.round(w*d)||canvas.height!==Math.round(h*d)) {
      canvas.width=Math.round(w*d);canvas.height=Math.round(h*d);
    }
    const compact=w<740;
    const burst=ease((t-.3)/1.15),close=ease((t-4.1)/1.22);
    const journey=ease((t-1.58)/1.95);
    const dest=orbit.getBoundingClientRect();
    const radius=Math.min(w*.51,h*.77);
    const fly = Math.sin(Math.PI*ease((t-1.2)/1.53)) - Math.sin(Math.PI*ease((t-2.73)/1.52));
    const base=mix(radius*(1+.21*Math.sin(t*.85)+Math.abs(fly)*.21),dest.width*.38,close);
    fade=mix(fade,pointer,.07);
    const cx=mix(w*(.5+(.1-.2*journey-.14*fly)*burst+fade*.035),dest.left+dest.width/2,close);
    const cy=mix(h*(.5-.055*burst),Math.min(h*.86,dest.top+dest.height/2),close);
    const tilt=-.36+.095*Math.sin(t*1.4)+fade*.1;
    const cs=Math.cos(tilt),sn=Math.sin(tilt);
    function project(r,a,y) {
      const z=r*Math.sin(a);
      const k=1/(1.9-.79*z);
      const dx=r*Math.cos(a),dy=(.32+.1*journey)*z+y;
      return [cx+(dx*cs-dy*sn)*base*k*burst,cy+(dx*sn+dy*cs)*base*k*burst,k];
    }
    ctx.setTransform(d,0,0,d,0,0);
    ctx.globalAlpha=1;
    ctx.fillStyle="#071311";ctx.fillRect(0,0,w,h);
    glow(cx,cy,base*1.3,"rgba(29,91,78,.48)");
    ctx.globalCompositeOperation="lighter";
    const flash=Math.exp(-Math.pow((t-.62)/.28,2));
    for (let i=0;i<dust.length;i++) {
      const s=dust[i];
      if(i%5===0) {
        ctx.fillStyle="#94bcb1";ctx.globalAlpha=.12+.24*s.speed;
        ctx.fillRect(s.power*w,s.speed*h,1,1);
        continue;
      }
      if (!burst || (compact && i%2)) continue;
      const a=s.a+t*(.22+.16/(.1+s.r))+.5*journey;
      const [x,y,k]=project(s.r,a,s.h);
      if (x<0||x>w||y<0||y>h) continue;
      const size=Math.max(.65,k*(s.speed*2+.36));
      ctx.globalAlpha=burst*(.1+.74*s.power)*Math.min(1,k*1.25);
      ctx.fillStyle=i%11?"#a5e1d6":"#f4a169";
      if(s.power>.98 && !compact) {
        ctx.font="11px monospace";ctx.fillText("·+*01"[i%5],x,y);
      } else ctx.fillRect(x,y,size,size);
    }
    ctx.globalAlpha=burst;
    for (let j=0;j<5;j++) {
      ctx.beginPath();
      for(let n=0;n<=148;n++){
        const [x,y]=project(.37+j*.21,n*tau/148+t*.25,0);
        if(n)ctx.lineTo(x,y);else ctx.moveTo(x,y);
      }
      ctx.strokeStyle="rgba(144,217,194,.22)";ctx.lineWidth=.7;ctx.stroke();
    }
    if (t<1) {
      ctx.globalAlpha=1-ease((t-.32)/.6);
      ctx.fillStyle="#e5f5eb";ctx.font="26px monospace";
      ctx.fillText("[",cx-28-100*burst,cy+8);
      ctx.fillText("]",cx+12+100*burst,cy+8);
    }
    const works=data.representatives.slice(0,2);
    const idx=t<2.74?0:Math.min(1,works.length-1);
    const lit=ease((t-1.05)/.34)*(1-ease((t-4.02)/.32));
    works.forEach((work,j)=>{
      const [x,y]=project(.82,j*Math.PI+(t-2.65)*.47-.1,0);
      const selected=j===idx;
      const hue=selected?"#ffc096":"#a6e6ce";
      ctx.lineWidth=.85;ctx.strokeStyle=hue;
      ctx.globalAlpha=lit*.66;
      ctx.beginPath();ctx.moveTo(cx,cy);ctx.lineTo(x,y);ctx.stroke();
      const links=clusters[j];
      links.forEach((p,i)=>{
        const [px,py]=project(.65+.52*((i*17%31)/31),j*Math.PI+(t-2.65)*.47+.98*Math.sin(i*2.4),.26*Math.cos(i*3.3));
        ctx.globalAlpha=lit*(selected ? .24 : .12);
        ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(px,py);ctx.stroke();
        ctx.globalAlpha=lit*.9;dot(px,py,p.impact==="confirmed"?2.3:1.3,hue);
      });
      ctx.globalAlpha=lit;
      glow(x,y,selected?50:24,selected?"#b94e22":"#25856a");
      dot(x,y,selected?5:3,hue);
      ctx.beginPath();ctx.arc(x,y,selected?12+3*Math.sin(t*6):9,0,tau);ctx.stroke();
      if(selected && !compact){
        ctx.fillStyle=hue; ctx.font="12px monospace";
        ctx.fillText("0"+(j+1)+" / "+(work.year||work.paper?.year||""),x+19,y-11);
      }
    });
    ctx.globalAlpha=1;
    glow(cx,cy,24+flash*160+burst*55,"#327869");
    glow(cx,cy,8+flash*47+burst*13,"#b9fce9");
    dot(cx,cy,2.4+flash*6,"#fff");
    ctx.globalCompositeOperation="source-over";
    ctx.globalAlpha=1;
    if(lastTitle!==idx){
      lastTitle=idx;
      const work=works[idx];
      label.querySelector("small").textContent=work?["0"+(idx+1),work.year||work.paper?.year,data.scholar.name].filter(Boolean).join("   /   "):"";
      label.querySelector("strong").textContent=work?.title||"";
    }
    const reveal=lit*(works.length>1?ease(Math.abs(t-2.74)/.27):1);
    label.style.opacity=reveal;
    label.style.transform="translateY("+((1-reveal)*18)+"px)";
    if (compact && h<440) label.style.maxWidth="76%";
    else label.style.maxWidth="";
    stage.style.setProperty("--film",clamp(t/5.4));
    stage.style.opacity=1-ease((t-4.65)/.72);
    stage.style.clipPath=close>0?"circle("+((1-close)*Math.hypot(w,h)+base*.32)+"px at "+cx+"px "+cy+"px)":"none";
    raf=requestAnimationFrame(paint);
  }
  function play() {
    if (!ctx || !data || active || pref.matches || document.hidden) return;
    window.scrollTo(0,0);
    lastTitle=-1;
    active=true;
    stage.hidden=false;
    for(const el of elements)el.inert=true;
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
  stage.onpointermove=e=>{pointer=e.clientX/innerWidth-.5;};
  skip.onclick=stop;
  stage.onclick=stop;
  document.addEventListener("keydown",e=>{if(active && (e.key==="Escape"||e.key===" ")){e.preventDefault();stop();}});
  document.addEventListener("visibilitychange",()=>{if(document.hidden)stop();});
  window.addEventListener("beforeprint",stop);
  window.addEventListener("popstate",stop);
})();
