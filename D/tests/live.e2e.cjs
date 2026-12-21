"use strict";
// Works with a completed public investigation, without relying on a particular title or sample size.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const base = process.env.DASHBOARD_URL || "http://127.0.0.1:8877/";
const out = path.resolve(process.env.E2E_OUTPUT || "D/runs/live-e2e");
fs.mkdirSync(out, {recursive:true});

async function check() {
  const browser = await chromium.launch({channel:process.env.E2E_CHANNEL || "msedge", headless:true});
  try {
    const context = await browser.newContext({viewport:{width:1500,height:970}, reducedMotion:"reduce"});
    const page = await context.newPage();
    const errors = [], requests = [];
    page.on("pageerror", err => errors.push(err.message));
    const response = await page.request.get(new URL("/run/dashboard.json", base).href);
    assert.equal(response.status(), 200);
    const data = await response.json();
    const evidence = p => p.occurrences.filter(o => !o.isolated);
    const papers = data.pairs.filter(p => evidence(p).length);
    const multi = papers.find(p => evidence(p).length > 1 && evidence(p).every(o => o.quote));
    assert(multi, "Choose a run with a repeated citation");
    const all = data.pairs.flatMap(p => p.occurrences);
    assert(all.every(o => !o.authorized), "Use a public investigation");
    const counts = {};
    const active = page.locator("#paper-list tbody tr");
    const filter = (k,v) => page.locator("#filter-"+k).selectOption(v);
    const capture = name => page.screenshot({path:path.join(out, name+".png")});
    async function verify(mode) {
      await page.locator("#page-results").waitFor();
      const stats = await page.locator(".stat b").allTextContents();
      const c = data.coverage;
      assert.deepEqual(stats.slice(0,4).map(Number), [c.candidate_papers,c.located_papers,
        all.filter(o => !o.isolated).length, all.filter(o => o.isolated).length]);
      const people = data.authors.filter(a => !a.human_assisted);
      const nAuthors = new Set(people.map(a => a.identity_key || a.id || a.name)).size;
      assert.equal(nAuthors, c.public_auto_identities);
      assert((await page.locator("#funnel").innerText()).includes("已取得全文 "+c.fulltext_papers));
      assert(await page.locator("#graph").isVisible());
      await capture(mode+"-results");
      await page.locator("#toggle-list").click();
      assert.equal(await active.count(), papers.length);
      for (const [k,v,condition] of [
        ["identity","verified",p=>people.some(a=>a.work===p.citing_id)],
        ["identity","before_publication",p=>people.some(a=>a.work===p.citing_id && a.timing==="before_publication")],
        ["impact","confirmed",p=>evidence(p).some(o=>o.impact==="confirmed")],
        ["mood","mixed",p=>evidence(p).some(o=>o.sentiment==="mixed")],
        ["usage","other",p=>evidence(p).some(o=>o.usage.includes("other"))]
      ]) {
        await filter(k,v);
        const expected = papers.filter(condition).map(p=>p.citing_title);
        assert.deepEqual(await active.locator("b").allTextContents(),expected);
        counts[v] = expected.length;
        await filter(k,"");
      }
      await filter("identity","verified");
      await filter("impact","confirmed");
      const positive = papers.filter(p=>people.some(a=>a.work===p.citing_id) && evidence(p).some(o=>o.impact==="confirmed"));
      counts.verified_confirmed = positive.length;
      assert.deepEqual(await active.locator("b").allTextContents(),positive.map(p=>p.citing_title));
      await capture(mode+"-verified");
      await filter("identity","");
      await filter("impact","");
      await active.nth(papers.indexOf(multi)).locator("button").click();
      const switches = page.locator("#occ-switch [data-switch]");
      assert.equal(await switches.count(),evidence(multi).length);
      for (const [i,o] of evidence(multi).entries()) {
        await switches.nth(i).click();
        assert.equal(await page.locator("#evidence-body mark").textContent(),o.quote);
        const text = await page.locator("#evidence-body").textContent();
        if (o.version) assert(text.includes(o.version));
        if (o.page) assert(text.includes("页码 "+o.page));
      }
      await capture(mode+"-evidence");
      await page.locator("#back-graph").click();
      console.log("PASS",mode,stats,counts,nAuthors);
    }
    await page.goto(new URL("?run=1",base).href);
    await page.locator("#page-home").waitFor();
    await page.locator('[data-page="results"]').click();
    await verify("online");
    await page.locator('[data-goto="export"]').click();
    const save = page.waitForEvent("download");
    await page.locator("#export").click();
    const file = path.join(out,"report-offline.html");
    await (await save).saveAs(file);
    await context.setOffline(true);
    page.on("request",r=>{if (/^https?:/.test(r.url())) requests.push(r.url());});
    await page.goto(pathToFileURL(file).href+"#results");
    await verify("offline");
    assert.equal(await page.locator("script[src],link[rel=stylesheet]").count(),0);
    await page.setViewportSize({width:390,height:844});
    for (const name of ["results","evidence","home"]) {
      await page.locator('[data-page="'+name+'"]').click();
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),name);
      await capture("mobile-"+name);
    }
    assert.deepEqual(requests,[]);
    assert.deepEqual(errors,[]);
    fs.writeFileSync(path.join(out,"checks.json"),JSON.stringify({coverage:data.coverage,counts,errors,requests},null,2));
    console.log("PASS mobile, offline requests, browser exceptions");
  } finally {await browser.close();}
}
check().catch(error=>{console.error(error);process.exitCode=1;});