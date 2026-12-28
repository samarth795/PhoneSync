if (!process.env.QA_DIR) throw Error("Run via tests/browser/mock.sh");
const { chromium } = require("playwright");
(async () => {
  const b = await chromium.launch({
    executablePath: "/usr/bin/chromium",
    args: ["--no-sandbox"],
  });
  const p = await b.newPage({ viewport: { width: 1360, height: 900 } });
  p.setDefaultTimeout(12000);
  let n = 0,
    max = 0;
  const thumbs = (r) => r.url().includes("/thumbnail");
  p.on("request", (r) => {
    if (thumbs(r)) max = Math.max(max, ++n);
  });
  for (const e of ["requestfailed", "requestfinished"])
    p.on(e, (r) => {
      if (thumbs(r)) n--;
    });
  try {
    await p.goto("http://127.0.0.1:18762");
    await p.getByText("Get started").click();
    await p.waitForSelector("[data-item-id]");
    await p.waitForTimeout(500);
    console.log(
      await p.evaluate(async () => {
        const el = document
          .querySelector("[data-item-id]")
          .closest(".overflow-y-auto");
        const frames = [];
        let last = performance.now();
        for (let i = 0; i < 60; i++) {
          el.scrollTop = i * 550;
          await new Promise(requestAnimationFrame);
          let now = performance.now();
          frames.push(now - last);
          last = now;
        }
        return {
          mounted: document.querySelectorAll("[data-item-id]").length,
          height: el.scrollHeight,
          p50: frames.sort((a, b) => a - b)[30],
          p95: frames[57],
        };
      }),
    );
    let t = Date.now();
    await p.getByLabel("Search filename").fill("IMG_8999");
    await p.waitForFunction(
      () => document.querySelectorAll("[data-item-id]").length === 1,
    );
    console.log("search", Date.now() - t, "max requests incl aborts", max);
    t = Date.now();
    await p.locator("[data-item-id]").first().click();
    await p.waitForFunction(
      () => document.querySelector("[role=dialog] img")?.naturalWidth > 0,
    );
    console.log("preview", Date.now() - t);
  } finally {
    await b.close();
  }
})();
