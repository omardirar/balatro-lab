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
  await page.getByRole("button", { name: "Queue experiment" }).click();
  await page.getByText("Stop job").click();
  await page.getByText("cancelled", { exact: true }).first().waitFor();
  await page.getByRole("button", { name: "Start cycles" }).click();
  await page.getByRole("button", { name: "Pause cycles" }).click();
  await page.getByRole("button", { name: "Start cycles" }).waitFor();
  await page.setViewportSize({ width: 390, height: 820 });
  assert(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
  assert.deepEqual(errors, []);
} finally {
  await browser?.close();
  api.kill();
}
