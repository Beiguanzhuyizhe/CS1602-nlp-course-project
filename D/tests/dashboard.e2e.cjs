"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {pathToFileURL} = require("node:url");
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || "playwright");

const base = process.env.DASHBOARD_URL || "http://127.0.0.1:8877/";
const output = path.resolve(process.env.E2E_OUTPUT || "D/runs/dashboard-e2e");
const checks = [];
fs.mkdirSync(output, {recursive: true});

async function check(name, test) {
  await test();
  checks.push(name);
  console.log("PASS", name);
}

async function run() {
  const browser = await chromium.launch({channel: "msedge", headless: true});
  try {
    const captureVideo = process.env.DASHBOARD_RECORD_VIDEO === "1";
    const context = await browser.newContext({viewport: {width: 1600, height: 1000}, colorScheme:"light", reducedMotion: "reduce",
      ...(captureVideo ? {recordVideo:{dir:output,size:{width:1280,height:800}}} : {})});
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    const capture = name => page.screenshot({path: path.join(output, name + ".png"), fullPage: true});
    const report = new URL("/run/dashboard.json", base);
    const response = await page.request.get(report.href);
    assert.equal(response.status(), 200);
    const data = await response.json();
    const dimerec = data.pairs.find(pair => pair.citing_title.includes("DimeRec"));
    const expected = data.pairs.flatMap(pair => pair.occurrences);
    const valid = expected.filter(item => !item.isolated);
    const source = new URL(base);
    source.searchParams.set("run", "1");

    await page.goto(source.href);
    await page.locator("#page-home").waitFor();
    await capture("01-home");
    await page.locator(".hero-next").click();
    await page.locator("#page-setup").waitFor();
    await capture("02-setup");
    await page.locator('[data-page="progress"]').click();
    await capture("03-progress");
    await page.locator('[data-page="results"]').click();

    await check("真实报告覆盖统计与运行结果一致", async () => {
      const stats = await page.locator(".stat b").allTextContents();
      assert.deepEqual(stats.slice(0, 4).map(Number), [
        data.coverage.candidate_papers, data.coverage.located_papers, valid.length, expected.length - valid.length
      ]);
      assert((await page.locator("#funnel").innerText()).includes("已取得全文 " + data.coverage.fulltext_papers));
      assert((await page.locator("#sidebar").innerText()).includes("DimeRec"));
      const graph = page.locator("#graph");
      const bounds = await graph.boundingBox();
      const before = await graph.screenshot();
      await page.mouse.move(bounds.x + 70, bounds.y + 70);
      await page.mouse.down();
      await page.mouse.move(bounds.x + 95, bounds.y + 84, {steps: 5});
      await page.mouse.up();
      assert(!before.equals(await graph.screenshot()));
      await page.locator("#reset").click();
      await capture("04-results");
    });
    await check("图谱暂停、缩放、复位与主题切换", async () => {
      const pause = page.locator("#pause");
      assert.equal(await pause.getAttribute("aria-pressed"), "true");
      const before = await page.locator("#graph").screenshot();
      await page.locator("#zoom-in").click();
      const enlarged = await page.locator("#graph").screenshot();
      assert(!before.equals(enlarged));
      await page.locator("#reset").click();
      assert(before.equals(await page.locator("#graph").screenshot()));
      await page.locator("#theme").click();
      assert.equal(await page.locator("html").getAttribute("data-theme"), "dark");
      await capture("04-results-dark");
      await page.locator("#theme").click();
    });
    await check("文献来源使用论文题名和公开出处", async () => {
      await page.locator(".reference-list summary").click();
      const reference = page.locator("#references a").filter({hasText: "DimeRec"});
      assert.equal(await reference.count(), 1);
      assert.match(await reference.getAttribute("href"), /^https:\/\/doi\.org\/10\.1145\/3701551\.3703555$/);
      assert((await reference.textContent()).includes("Wuchao Li 等 · 2025"));
      const forbidden = /占位|A交接包|未合并|Traceback|repeated_query|本地D模块/;
      assert(!forbidden.test(await page.locator("body").innerText()));
      await page.locator(".reference-list summary").click();
    });

    await check("真实 DimeRec 两处原句独立切换，返回保留筛选", async () => {
      await page.locator("#filter-work").selectOption(dimerec.target_id);
      await page.locator("#open-evidence").click();
      const occurrences = page.locator("[data-switch]");
      assert.equal(await occurrences.count(), dimerec.occurrences.length);
      for (const [index, occurrence] of dimerec.occurrences.entries()) {
        await occurrences.nth(index).click();
        assert.equal(await page.locator("#evidence-body mark").textContent(), occurrence.quote);
        assert((await page.locator("#evidence-body").innerText()).includes("页码 " + occurrence.page));
        await capture(index === 0 ? "05-evidence" : "06-evidence-second");
      }
      await page.locator("#back-graph").click();
      assert.equal(await page.locator("#filter-work").inputValue(), dimerec.target_id);
    });
    await check("列表与图谱共用筛选，隔离记录单独计数", async () => {
      await page.locator("#filter-work").selectOption("");
      await page.locator("#toggle-list").click();
      const displayed = page.locator("#paper-list tbody tr");
      assert.equal(await displayed.count(), data.pairs.filter(pair => pair.occurrences.some(item => !item.isolated)).length);
      await page.locator("#filter-isolated").check();
      assert.equal(await displayed.count(), data.pairs.length);
      assert((await page.locator("#filter-count").innerText()).includes((expected.length-valid.length) + " 处隔离记录"));
      const matches = data.pairs.filter(pair => pair.occurrences.some(item => item.usage.includes("method_adoption") && item.sentiment === "neutral"));
      await page.locator("#filter-usage").selectOption("method_adoption");
      await page.locator("#filter-mood").selectOption("neutral");
      assert.equal(await displayed.count(), matches.length);
      await page.locator("#filter-usage").selectOption("");
      await page.locator("#filter-mood").selectOption("");
      await capture("07-list");
    });
    await check("清单下载和完整静态报告断网验证", async () => {
      await page.locator('[data-goto="export"]').click();
      await capture("08-export");
      let pending = page.waitForEvent("download");
      await page.locator("#export-manifest").click();
      const manifest = path.join(output, "investigation-manifest.json");
      await (await pending).saveAs(manifest);
      assert.equal(JSON.parse(fs.readFileSync(manifest)).execution.package_hash, data.reproduction.execution.package_hash);
      pending = page.waitForEvent("download");
      await page.locator("#export").click();
      const file = path.join(output, "dashboard-export.html");
      await (await pending).saveAs(file);
      await context.setOffline(true);
      await page.goto(pathToFileURL(file).href + "#results");
      await page.locator("#open-evidence").click();
      assert.equal(await page.locator("#evidence-body mark").textContent(), dimerec.occurrences[0].quote);
      await page.locator('[data-switch="1"]').click();
      assert.equal(await page.locator("#evidence-body mark").textContent(), dimerec.occurrences[1].quote);
      assert.equal(await page.locator("script[src],link[rel=stylesheet]").count(), 0);
      await context.setOffline(false);
    });
    await check("移动端首页与证据无横向页面溢出", async () => {
      await page.setViewportSize({width: 390, height: 844});
      await page.goto(source.href);
      await page.locator("#page-home").waitFor();
      const checkWidth = async () => assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await checkWidth();
      await capture("09-mobile-home");
      await page.locator('[data-page="evidence"]').click();
      await checkWidth();
      await capture("10-mobile-evidence");
    });
    await check("图谱涟漪与入场动效遵循减少动画设置", async () => {
      const motion = await browser.newContext({viewport:{width:1440,height:1050},reducedMotion:"no-preference"});
      await motion.addInitScript(() => {
        window.testMotion = {ripples:0, entries:0};
        const arc = CanvasRenderingContext2D.prototype.arc;
        CanvasRenderingContext2D.prototype.arc = function(...args) {
          if (this.canvas.id === "graph" && args[2] > 22) window.testMotion.ripples++;
          return arc.apply(this,args);
        };
        const animate = Element.prototype.animate;
        Element.prototype.animate = function(keyframes, options) {
          if (Array.isArray(keyframes) && keyframes[0]?.transform === "translateY(12px)") window.testMotion.entries++;
          return animate.call(this,keyframes,options);
        };
      });
      const windowPage = await motion.newPage();
      await windowPage.goto(new URL("/#home",base).href);
      await windowPage.locator(".home-bottom").scrollIntoViewIfNeeded();
      await windowPage.waitForFunction(() => window.testMotion.entries > 0);
      await windowPage.locator("#browse-demo").click();
      const graph = windowPage.locator("#graph");
      const box = await graph.boundingBox();
      const scale = Math.min(box.width / 1030, box.height / 200, 1.12);
      const point = [box.x + box.width * .53 + 225 * scale, box.y + box.height / 2 - 50 * scale];
      await windowPage.mouse.move(...point);
      await windowPage.waitForFunction(() => window.testMotion.ripples > 0);
      await windowPage.emulateMedia({reducedMotion:"reduce"});
      await windowPage.waitForFunction(() => document.documentElement.dataset.motion === "reduce");
      await windowPage.mouse.move(box.x + 8, box.y + 8);
      const stopped = await windowPage.evaluate(() => window.testMotion.ripples);
      await windowPage.mouse.move(...point);
      await windowPage.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      assert.equal(await windowPage.evaluate(() => window.testMotion.ripples), stopped);
      await motion.close();
    });
    assert.deepEqual(errors, []);
    fs.writeFileSync(path.join(output, "dashboard-results.json"), JSON.stringify({
      checks, browserErrors: errors, coverage: data.coverage,
      dimerec: dimerec.occurrences.map(item => ({page: item.page, page_end: item.page_end, section: item.section}))
    },null,2));
    await context.close();
    if (captureVideo) {
      const rawVideo = await page.video().path();
      const target = path.join(output,"dashboard-walkthrough.webm");
      if (fs.existsSync(target)) fs.unlinkSync(target);
      fs.renameSync(rawVideo,target);
    }
  } finally {
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
