if (!process.env.QA_DIR) throw Error("Run via tests/browser/mock.sh");
const { chromium } = require("playwright");
(async () => {
  const b = await chromium.launch({
    executablePath: "/usr/bin/chromium",
    args: ["--no-sandbox"],
  });
  const url = "http://127.0.0.1:18762",
    p = await b.newPage();
  try {
    if (!(await (await p.request.get(url + "/api/health")).json()).mock_mode)
      throw Error("Expected mock server");
    p.setDefaultTimeout(6000);
    await p.route("**/api/devices/events", (r) => r.abort());
    for (const [status, title] of [
      ["locked", "Unlock your iPhone"],
      ["trust_required", "Trust this computer"],
      ["unavailable", "iPhone unavailable"],
      ["error", "USB check failed"],
    ]) {
      await p.route("**/api/devices", (r) =>
        r.fulfill(
          status === "error"
            ? { status: 503, json: { message: "Open Apple Devices" } }
            : { json: [{ id: "mock", name: "iPhone", status }] },
        ),
      );
      await p.goto(url);
      if (status === "locked") await p.getByText("Get started").click();
      await p.getByRole("heading", { name: title, exact: true }).waitFor();
      console.log(status);
    }
  } finally {
    await b.close();
  }
})();
