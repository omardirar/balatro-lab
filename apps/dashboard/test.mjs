import { chromium } from "playwright-core";
import { strict as assert } from "node:assert";
import { spawn } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
const env = { ...process.env, LAB_HOME: mkdtempSync(tmpdir() + "/lab-ui-") };
delete env.DATABASE_URL;
const api = spawn(
  ".venv/bin/python",
  [
    "-m",
    "uvicorn",
    "backend.app:app",
    "--host",
    "127.0.0.1",
    "--port",
    "18765",
  ],
  { cwd: "../..", env, stdio: "inherit" },
);
let browser;
try {
  browser = await chromium.launch({
    executablePath: "/usr/bin/chromium",
    args: ["--disable-background-networking"],
  });
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  for (let i = 0; i < 40; i++) {
    if (api.exitCode !== null) throw Error("test API failed");
    try {
      if ((await fetch("http://127.0.0.1:18765/health")).ok) break;
    } catch {}
    await page.waitForTimeout(200);
  }
  await page.goto("http://127.0.0.1:18765/lab/");
  await page.getByRole("button", { name: "START RESEARCH", exact: true }).click();
  await page.getByRole("button", { name: "PAUSE RESEARCH", exact: true }).click();
  await page.getByRole("button", { name: "RESUME RESEARCH", exact: true }).click();
  await page.getByRole("button", { name: "STOP RESEARCH", exact: true }).click();
  await page.getByRole("button", { name: "START RESEARCH", exact: true }).waitFor();
  await page.setViewportSize({ width: 360, height: 820 });
  for (const tab of ["Scientist", "Experiments", "Mastery", "Memory", "Overview"]) {
    await page.getByRole("link", { name: tab, exact: true }).click();
    await page.getByRole("heading", { name: tab, exact: true }).waitFor();
    assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth), tab);
  }
  await page.getByRole("link", { name: "Mastery", exact: true }).click();
  await page.locator(".coverage .cell").first().waitFor();
  assert.equal(await page.locator(".coverage .cell").count(), 120);
  await page.locator(".coverage .cell").first().click();
  await page.getByText("Insufficient evidence.", { exact: false }).waitFor();
  assert.equal((await page.request.get("http://127.0.0.1:18765/lab/manifest.webmanifest")).status(), 200);
  await page.evaluate(() => navigator.serviceWorker.ready);
  assert.equal(await page.evaluate(async () => (await caches.match("/api/lab/overview")) === undefined), true);
  assert.equal(await page.evaluate(async () => Boolean(await caches.match("/lab/app.js"))), true);
  await page.context().setOffline(true);
  await page.reload();
  await page.getByRole("heading", { name: "Mastery", exact: true }).waitFor();
  assert.deepEqual(errors, []);
} finally {
  await browser?.close();
  api.kill();
}
