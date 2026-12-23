import { chromium } from "playwright-core";
import { strict as assert } from "node:assert";
import { execFileSync, spawn } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
const env = { ...process.env, LAB_HOME: mkdtempSync(tmpdir() + "/lab-ui-") };
delete env.DATABASE_URL;
execFileSync(
  ".venv/bin/python",
  [
    "-c",
    `
from balatro_lab import store
from tests.test_notebook import fixture_job
from tests.test_autonomy import direction
store.init()
job=fixture_job(wins=0)
for kind in ("ranking","agent","planning","failed","replication"):
    j=store.submit(store.Spec(kind="prototype",games=8))
    store.log(j,"direction",**direction(question="Does this improve the benchmark?",operation="prototype").model_dump())
    store.log(j,"study_design",track="Timing",protocol=kind,language="python",hypothesis="Recorded fixture "+kind)
    store.log(j,"study_protocol",split="development",workspace="test")
    if kind=="failed":
        store.log(j,"study_result",failed=True)
    elif kind=="ranking":
        store.log(j,"study_result",metric="runtime",speedup=1.5,baseline=3000,candidate=2000,tests=4,scores=64,positions=8)
    else:
        result=store.events(job,"results",1)[0]["payload"]
        store.log(j,"study_result",**result)
        if kind in ("agent","planning"):
            store.log(j,"reference_result",objective="gold",reference="stable",player_job=j,results=result)
        if kind=="planning":
            store.log(j,"gate_plan",pair="12345678abcdef")
            store.log(j,"gate_transfer",configurations=120,passed=False,pooled_delta=0,gold_delta=0,
                      rechecked=15,negative_cells=[],unresolved_cells=[],gold_by_deck={"red":{"pairs":20,"delta":0,"ci95":None}})
            store.log(j,"gate_decision",eligible=False,reason="Transfer gain unconfirmed")
    with store.db() as c:
        c.execute("update jobs set status='done' where id=?",(j,))
store.log(job,"game",side="candidate",seed="D1",actions=[["SelectBlind"]],build=["j_joker"],ante=1,won=False,cash=[])
`,
  ],
  { cwd: "../..", env },
);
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
    executablePath: process.env.CHROMIUM_PATH || "/usr/bin/chromium",
    args: ["--disable-background-networking"],
  });
  const page = await browser.newPage();
  const errors = [];
  const calls = [];
  page.on("request", (r) => {
    if (r.url().includes("/api/lab/")) calls.push(r.url());
  });
  page.setDefaultTimeout(7000);
  page.on("pageerror", (e) => errors.push(String(e)));
  for (let i = 0; i < 40; i++) {
    if (api.exitCode !== null) throw Error("test API failed");
    try {
      if ((await fetch("http://127.0.0.1:18765/health")).ok) break;
    } catch {}
    await page.waitForTimeout(200);
  }
  await page.goto("http://127.0.0.1:18765/lab/");
  await page
    .getByRole("button", { name: "START RESEARCH", exact: true })
    .click();
  await page
    .getByRole("button", { name: "PAUSE RESEARCH", exact: true })
    .click();
  await page
    .getByRole("button", { name: "RESUME RESEARCH", exact: true })
    .click();
  await page
    .getByRole("button", { name: "STOP RESEARCH", exact: true })
    .click();
  await page
    .getByRole("button", { name: "START RESEARCH", exact: true })
    .waitFor();
  assert(
    !calls.some((path) =>
      /experiments|memory|conversation|notes|matrix/.test(path),
    ),
  );
  await page.getByText(/Worker heartbeat is stale/).waitFor();
  for (const width of [360, 390]) {
    await page.setViewportSize({ width, height: 820 });
    for (const tab of [
      "Scientist",
      "Experiments",
      "Mastery",
      "Memory",
      "Overview",
    ]) {
      await page.getByRole("link", { name: tab, exact: true }).click();
      await page.getByRole("heading", { name: tab, exact: true }).waitFor();
      if (tab === "Overview") {
        await page.getByText(/Fixed reference · Gold Stake/).waitFor();
      }
      if (tab === "Scientist") {
        await page.getByText(/Adaptive allocation/).click();
        await page.getByText(/shares are exploration priorities/).waitFor();
      }
      if (tab === "Experiments") {
        await page.locator(".entry").last().click();
        await page.getByText("Baseline", { exact: true }).first().waitFor();
        await page.getByText(/Games and action traces/).click();
        await page.getByLabel("Recorded game").selectOption({ index: 1 });
        await page.getByText(/SelectBlind/).waitFor();
      }
      assert(
        await page.evaluate(() => document.body.scrollWidth <= innerWidth),
        tab,
      );
    }
    await page.getByRole("link", { name: "Mastery", exact: true }).click();
    await page.locator(".coverage .cell").first().waitFor();
    assert.equal(await page.locator(".coverage .cell").count(), 120);
    await page.locator(".coverage .cell").nth(15).click();
    await page.getByText("Latest experimental measurement").waitFor();
    await page.getByText("Current universal incumbent").waitFor();
    await page.locator(".coverage .cell").first().click();
    await page.getByText("Insufficient evidence.", { exact: false }).waitFor();
    assert(
      await page.evaluate(() =>
        [...document.querySelectorAll("nav a,button,select")].every(
          (el) => !el.offsetHeight || el.offsetHeight >= 44,
        ),
      ),
    );
  }
  await page.getByRole("link", { name: "Experiments", exact: true }).click();
  for (const [i, label] of ["ranking","agent","planning","failed","replication"].entries()) {
    await page.goto("http://127.0.0.1:18765/lab/#experiments/" + (i+2));
    await page.getByRole("heading",{name:"Experiment #"+(i+2),exact:true}).waitFor();
    await page.getByText("Pre-registered research proposal").waitFor();
    const body=await page.locator("main").innerText();
    assert(!body.includes("undefined"), label);
    if (label==="planning") {
      await page.getByText("Transfer evidence").click();
      await page.getByText("Red · 20 pairs").waitFor();
      assert(body.includes("Transfer gain unconfirmed"));
    }
    if (label==="ranking") assert(!body.includes("Baseline wins"));
    if (label==="failed") assert(body.includes("No valid benchmark"));
  }
  await page.goto("http://127.0.0.1:18765/lab/#experiments/999");
  await page.getByText("Unknown experiment").waitFor();
  await page.goto("http://127.0.0.1:18765/lab/#mastery");
  assert.equal(
    (
      await page.request.get("http://127.0.0.1:18765/lab/manifest.webmanifest")
    ).status(),
    200,
  );
  await page.evaluate(() => navigator.serviceWorker.ready);
  assert.equal(
    await page.evaluate(
      async () => (await caches.match("/api/lab/overview")) === undefined,
    ),
    true,
  );
  assert.equal(
    await page.evaluate(async () => Boolean(await caches.match("/lab/app.js"))),
    true,
  );
  assert(
    await page.evaluate(async () =>
      (
        await Promise.all(
          (await caches.keys()).map(async (key) =>
            (await (await caches.open(key)).keys()).every(
              (req) => !req.url.includes("/api/"),
            ),
          ),
        )
      ).every(Boolean),
    ),
  );
  await page.context().setOffline(true);
  await page.reload();
  await page.getByRole("heading", { name: "Mastery", exact: true }).waitFor();
  assert.deepEqual(errors, []);
} finally {
  await browser?.close();
  api.kill();
}
