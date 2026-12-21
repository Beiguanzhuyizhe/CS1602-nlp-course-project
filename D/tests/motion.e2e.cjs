"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || "playwright");

const url = process.env.DASHBOARD_URL || "http://127.0.0.1:8883/";
const output = path.resolve(process.env.E2E_OUTPUT || "D/runs/motion-e2e");
fs.mkdirSync(output, {recursive: true});

async function run() {
  const browser = await chromium.launch({channel: "msedge", headless: true});
  try {
    const context = await browser.newContext({
      viewport: {width: 1440, height: 760}, colorScheme:"light", reducedMotion: "no-preference",
      ...(process.env.DASHBOARD_RECORD_VIDEO === "1" ?
        {recordVideo: {dir: output, size:{width: 1440, height:760}}} : {})
    });
    await context.addInitScript(() => {
      window.themeTransitions = 0;
      const transition = document.startViewTransition;
      if (transition) document.startViewTransition = (...args) => {
        window.themeTransitions++;
        return transition.apply(document,args);
      };
    });
    const page = await context.newPage();
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.goto(url);
    const whale = page.locator("#ascii-whale");
    await whale.waitFor();
    const readCanvas = () => whale.evaluate(el => el.toDataURL());
    const hasGlyphs = () => whale.evaluate(el => {
      const pixels = el.getContext("2d").getImageData(0, 0, el.width, el.height).data;
      for (let i = 3; i < pixels.length; i += 4) if (pixels[i]) return true;
      return false;
    });
    await page.waitForFunction(() => document.querySelector("#ascii-whale").width > 300);
    assert(await hasGlyphs());
    const cards = await page.locator(".orbit-card").evaluateAll(items =>
      items.map(item => {const r = item.getBoundingClientRect(); return {top:r.top,bottom:r.bottom};}));
    assert(cards[0].bottom < cards[1].top && cards[1].bottom < cards[2].top);
    const first = await readCanvas();
    await page.waitForFunction(snapshot => document.querySelector("#ascii-whale").toDataURL() !== snapshot, first);
    await page.screenshot({path: path.join(output,"ascii-whale.png"),fullPage:true});
    console.log("PASS 字符鲸在首页绘制并游动");

    const shift = () => page.locator(".orbit-card").first().evaluate(el => el.style.getPropertyValue("--orbit-depth"));
    const beforeScroll = await shift();
    await page.evaluate(() => window.scrollTo(0, 210));
    await page.waitForFunction(previous =>
      document.querySelector(".orbit-card").style.getPropertyValue("--orbit-depth") !== previous,beforeScroll);
    assert(Number.parseFloat(await shift()) > Number.parseFloat(beforeScroll));
    await page.evaluate(() => window.scrollTo(0, 0));
    console.log("PASS 轨道卡片随滚动产生分层位移");

    const button = page.locator("#theme");
    const supported = await page.evaluate(() => typeof document.startViewTransition === "function");
    await button.click();
    await page.waitForFunction(() => document.documentElement.dataset.theme === "dark");
    assert.equal(await page.evaluate(() => window.themeTransitions), supported ? 1 : 0);
    if (supported) assert.match(await page.locator("html").evaluate(el => el.style.getPropertyValue("--theme-radius")), /px$/);
    await page.screenshot({path:path.join(output,"dark-theme.png"),fullPage:true});
    console.log("PASS 主题转换使用按钮坐标与可用的视图过渡");

    await page.emulateMedia({reducedMotion: "reduce"});
    await page.waitForFunction(() =>
      document.documentElement.dataset.motion === "reduce" &&
      document.querySelector(".orbit-card").style.getPropertyValue("--orbit-depth") === "0px");
    const still = await readCanvas();
    await page.waitForTimeout(180);
    assert.equal(await readCanvas(), still);
    await button.click();
    assert.equal(await page.locator("html").getAttribute("data-theme"), "light");
    assert.equal(await page.evaluate(() => window.themeTransitions), supported ? 1 : 0);
    assert.deepEqual(errors, []);
    console.log("PASS 减少动画固定字符鲸与卡片，并即时切换主题");
    const video = page.video();
    await context.close();
    if (video) {
      await video.saveAs(path.join(output,"dashboard-motion.webm"));
      await video.delete();
    }
  } finally {
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
