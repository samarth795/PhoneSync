if (!process.env.QA_DIR) throw Error("Run via tests/browser/mock.sh");
const { chromium } = require("playwright"),
  assert = require("node:assert/strict");
(async () => {
  const browser = await chromium.launch({
    executablePath: "/usr/bin/chromium",
    args: ["--no-sandbox"],
  });
  try {
    const page = await browser.newPage();
    await page.goto("http://127.0.0.1:18763/");
    for (const [w, h] of [
      [1440, 950],
      [1024, 800],
      [768, 900],
      [390, 844],
      [320, 720],
    ]) {
      await page.setViewportSize({ width: w, height: h });
      for (const theme of ["light", "dark"]) {
        await page.selectOption("#theme", theme);
        await page.locator("#slider").focus();
        await page.keyboard.press("ArrowLeft");
        assert.equal(
          await page.evaluate(() => document.documentElement.scrollWidth),
          w,
        );
        if (w === 1440 || w === 390)
          await page.screenshot({
            path: process.env.QA_DIR + "/site-" + w + theme + ".png",
          });
      }
    }
    assert.equal(await page.locator("a[download]").count(), 2);
    console.log("10 viewport/theme cases pass");
  } finally {
    await browser.close();
  }
})();
