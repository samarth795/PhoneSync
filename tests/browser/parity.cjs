if (!process.env.QA_DIR) throw Error("Run via tests/browser/mock.sh");
const { chromium } = require("playwright"),
  assert = require("node:assert/strict");
(async () => {
  const b = await chromium.launch({
    executablePath: "/usr/bin/chromium",
    args: ["--no-sandbox"],
  });
  const url = "http://127.0.0.1:18762",
    p = await b.newPage(),
    q = await b.newPage({ viewport: { width: 390, height: 844 } });
  const errors = [];
  let beats = 0;
  for (const t of [p, q]) {
    t.setDefaultTimeout(8500);
    t.on("pageerror", (e) => errors.push(e.message));
  }
  q.on("request", (r) => {
    if (r.url().includes("/heartbeat")) beats++;
  });
  const btn = (n, t = p) =>
    t.getByRole("button", { name: n, exact: true }).first().click();
  const nav = (n) => p.locator("nav").getByText(n, { exact: true }).click();
  try {
    if (!(await (await p.request.get(url + "/api/health")).json()).mock_mode)
      throw Error("Expected mock server");
    await p.goto(url);
    await btn("Get started");
    await p.waitForSelector("[data-item-id]");
    await p.getByRole("button", { name: /^Theme:/ }).click();
    assert(await p.locator("html.dark").count());
    for (const n of ["On This Day", "Largest files", "Shuffle"]) {
      await nav(n);
      await p.waitForSelector("[data-item-id]");
      await btn("Select");
      await p.locator("[data-item-id]").first().click();
      await btn("Save");
      await p.waitForSelector("#save-destination");
      await p.keyboard.press("Escape");
      console.log(n, "selection & save dialog");
    }
    await nav("Device");
    await p.waitForSelector("meter");
    await btn("Screenshots");
    await p.waitForSelector("[data-item-id]");
    await nav("Settings");
    const pref = p.getByLabel("Turn off automatically when I close PhoneSync");
    await pref.uncheck();
    await p.getByText("Saved", { exact: true }).waitFor();
    await nav("Device");
    await nav("Settings");
    assert(!(await pref.isChecked()));
    await pref.check();
    console.log("settings & stats");
    await nav("Wi-Fi Upload");
    await p.waitForSelector("#wifi-destination");
    await p.waitForTimeout(250);
    await p.locator("#wifi-destination").fill("relative");
    await btn("Open folder");
    await p.getByText(/Choose an absolute/).waitFor();
    await p
      .locator("#wifi-destination")
      .fill(process.env.QA_DIR + "/parity mobile transfer");
    await btn("Start upload session");
    await p.waitForSelector("#share-text");
    const session = await (
      await p.request.get(url + "/api/upload-session")
    ).json();
    await q.goto(url + "/upload");
    await q.getByLabel("6-digit upload code").fill(session.short_code);
    await btn("Connect", q);
    await q
      .getByRole("heading", { name: "Files & text from computer" })
      .waitFor();
    assert(
      await q.evaluate(
        () =>
          document.querySelector("#sharing").offsetTop <
          document.querySelector("#photos").offsetTop,
      ),
    );
    await p.locator("#share-text").fill("Message from desktop");
    await btn("Send text to phone");
    await q
      .getByText("Message from desktop", { exact: true })
      .first()
      .waitFor();
    await q.locator("#phone-share-text").fill("Message from phone");
    await btn("Send text to computer", q);
    await p.getByText("Message from phone", { exact: true }).first().waitFor();
    await p
      .locator("input[type=file]")
      .first()
      .setInputFiles({
        name: "check.txt",
        mimeType: "text/plain",
        buffer: Buffer.from("sample"),
      });
    await q.getByText("check.txt", { exact: true }).first().waitFor();
    await q.screenshot({
      path: process.env.QA_DIR + "/phone-parity.png",
      fullPage: true,
    });
    await q.waitForTimeout(20000);
    assert.equal(beats, 0);
    console.log("sharing & phone heartbeat isolation");
    await btn("Stop session");
    await nav("Settings");
    p.on("dialog", (d) => d.accept());
    await p.locator("main .power").click();
    await p.getByText("PhoneSync is off", { exact: true }).waitFor();
    console.log("shutdown ok");
    assert.deepEqual(errors, []);
  } catch (e) {
    console.error(e.message, errors);
    process.exitCode = 1;
  } finally {
    await b.close();
  }
})();
