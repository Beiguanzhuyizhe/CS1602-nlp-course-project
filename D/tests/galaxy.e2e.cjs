"use strict";
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const url = process.env.DASHBOARD_URL || "http://127.0.0.1:8884/?run=1";
const out = path.resolve(process.env.E2E_OUTPUT || "D/runs/galaxy-e2e");
fs.mkdirSync(out,{recursive:true});
(async()=>{
  const browser = await chromium.launch({channel:"msedge",headless:true});
  try {
    const page = await browser.newPage({viewport:{width:1200,height:740},reducedMotion:"no-preference"});
    const errors = [];
    page.on("pageerror",e=>errors.push(e.message));
    const snap = name => page.screenshot({path:path.join(out,name+".png")});
    const intro=page.locator("#opening");
    page.setDefaultTimeout(9000);
    await page.goto(url);
    await intro.waitFor();
    await page.waitForFunction(()=>document.querySelector(".flyby strong").textContent && +document.querySelector(".flyby").style.opacity>.9);
    const first = await page.locator(".flyby strong").innerText();
    await snap("01-galaxy");
    await page.waitForFunction(first=>document.querySelector(".flyby strong").textContent!==first && +document.querySelector(".flyby").style.opacity>.9,first);
    await snap("02-galaxy");
    await intro.waitFor({state:"hidden"});
    assert.equal(await page.locator("#motion").count(),0);
    await page.waitForTimeout(950);
    await snap("03-landing");
    await page.locator(".brand").click();
    await intro.waitFor();
    await page.keyboard.press("Escape");
    await intro.waitFor({state:"hidden"});
    for(const [selector,section] of [["#open-setup","setup"],["[data-page=progress]","progress"],["[data-page=results]","results"],["[data-page=evidence]","evidence"],["[data-page=results]","results"],["[data-goto=export]","export"]]) {
      await page.locator(selector).first().click();
      const panel=page.locator("#page-"+section);
      assert(await panel.isVisible());
      assert(await panel.evaluate(el=>el.getAnimations({subtree:true}).length>0),section);
    }
    await page.setViewportSize({width:390,height:844});
    await page.locator(".brand").click();
    await intro.waitFor();
    await page.waitForTimeout(1750);
    await snap("04-mobile");
    assert(await page.locator(".flyby").evaluate(el=>el.getBoundingClientRect().top>80 && el.scrollWidth<=el.clientWidth+1));
    await intro.locator("button").click();
    await intro.waitFor({state:"hidden"});
    await page.goto(url.split("#")[0]+"#results");
    await page.locator("#page-results").waitFor();
    assert(await intro.isHidden());
    assert.deepEqual(errors,[]);
    console.log("PASS two works, automatic landing, replay, Escape, six pages, mobile skip and deep link");
  } finally { await browser.close(); }
})().catch(e=>{ console.error(e); process.exitCode=1; });
