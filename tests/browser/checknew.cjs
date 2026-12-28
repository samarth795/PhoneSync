if (!process.env.QA_DIR) throw Error("Run via tests/browser/mock.sh");
const { chromium } = require("playwright"),
  assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({
    executablePath: "/usr/bin/chromium",
    args: ["--no-sandbox"],
  });
  const url = "http://127.0.0.1:18762",
    p = await b.newPage({ viewport: { width: 1360, height: 900 } }),
    q = await b.newPage({ viewport: { width: 390, height: 844 } });
  const errors = [];
  for (const t of [p, q]) {
    t.setDefaultTimeout(9000);
    t.on("pageerror", (e) => {
      console.log("JS error", e.message);
      errors.push(e.message);
    });
  }
  const btn = (n, t = p) =>
    t.getByRole("button", { name: n, exact: true }).first().click();
  const nav = (n) => p.locator("nav").getByText(n, { exact: true }).click();
  const shot = async (n) => {
    await p.waitForTimeout(450);
    await p.screenshot({ path: process.env.QA_DIR + "/" + n + ".png" });
  };
  try {
    if (!(await (await p.request.get(url + "/api/health")).json()).mock_mode)
      throw Error("Expected mock server");
    await p.request.delete(url + "/api/upload-session");
    await p.goto(url);
    await btn("Get started");
    await p.waitForSelector("[data-item-id]");
    await nav("Device");
    await p.waitForSelector("meter");
    await shot("twins");
    await btn("Compare years");
    await btn("Slide to compare");
    await p.keyboard.press("Escape");
    console.log("twins");
    await nav("Cleanup");
    await btn("Similar shots");
    await p.waitForTimeout(700);
    await btn("Stop scan");
    await p.getByText(/Stopped. Run/).waitFor();
    console.log("scan cancel");
    await nav("Photos");
    await btn("Select");
    for (let i = 0; i < 2; i++)
      await p.locator("[data-item-id]").nth(i).click();
    await btn("Clear selection");
    await btn("Undo");
    await btn("Compare");
    await p.keyboard.press("Escape");
    await btn("Save");
    await p.waitForTimeout(250);
    await p
      .locator("#save-destination")
      .fill(process.env.QA_DIR + "/ps-backup");
    await btn("Rehearse transfer");
    await p.waitForSelector(".rehearsal");
    await shot("rehearsal");
    await btn("Start saving");
    await p.getByText("Save complete", { exact: true }).waitFor();
    await p.keyboard.press("Escape");
    console.log("saved");
    await nav("Activity");
    await btn("Discard record");
    await btn("Undo");
    await p.waitForSelector("a[download]");
    console.log("activity");
    await nav("Photos");
    await p.locator("[data-item-id]").first().click();
    await btn("Send to phone");
    await p.waitForSelector("#wifi-destination");
    await p.waitForTimeout(200);
    await p.locator("#wifi-destination").fill(process.env.QA_DIR + "/ps-inbox");
    await btn("Start upload session");
    await p.getByText("Private JPG", { exact: true }).waitFor();
    const session = await (
      await p.request.get(url + "/api/upload-session")
    ).json();
    await q.goto(url + "/upload?token=" + session.token);
    await q.waitForSelector("#phone-share-text");
    await btn("Private JPG");
    await btn("Share with this session");
    await q.getByRole("button", { name: /Download Photo/ }).waitFor();
    console.log("private sharing");
    const download = q.waitForEvent("download");
    await q.getByRole("button", { name: /Download Photo/ }).click();
    console.log("download", (await download).suggestedFilename());
    await q
      .locator("input[type=file]")
      .setInputFiles({
        name: "demo.jpg",
        mimeType: "image/jpeg",
        buffer: Buffer.from("browser test mock"),
      });
    await q.getByRole("button", { name: /Upload 1 file/ }).click();
    await q.getByText("Send more", { exact: true }).waitFor();
    console.log("phone upload");
    await p.keyboard.press("Escape");
    await nav("Settings");
    await p
      .getByLabel("Turn off automatically when I close PhoneSync")
      .uncheck();
    await btn("Undo");
    await p.waitForTimeout(300);
    assert(
      await p
        .getByLabel("Turn off automatically when I close PhoneSync")
        .isChecked(),
    );
    console.log("settings undo");
    assert.deepEqual(errors, []);
  } catch (e) {
    console.error(e.message.slice(0, 600));
    await shot("newerror");
    process.exitCode = 1;
  } finally {
    await p.request.delete(url + "/api/upload-session");
    await b.close();
  }
})();
