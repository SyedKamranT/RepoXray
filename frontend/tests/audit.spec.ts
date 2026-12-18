import { test, expect } from "@playwright/test";

const base = process.env.TEST_URL || "http://localhost:3000";
test.use({
  viewport: { width: 1440, height: 944 },
  launchOptions: process.env.TEST_CHROME ? { channel: "chrome" } : {},
});
test.setTimeout(120000);
test.beforeEach(({ page }) => {
  page.setDefaultTimeout(15000);
});
test("exhausted output budget keeps unjudged candidates separate from a report", async ({
  page,
}) => {
  await page.route("**/api/runs/limited", (route) =>
    route.fulfill({
      json: {
        run_id: "limited",
        status: "error",
        error:
          "Concurrency reached the shared reasoning and answer limit twice.",
        unjudged_candidates: [
          {
            stage: "security",
            title: "Missing configuration default",
            file_path: "config.py",
            start_line: 12,
            end_line: 14,
            description: "Review the documented default.",
          },
        ],
      },
    }),
  );
  await page.goto(`${base}/audit/limited`);
  await expect(page.locator(".empty")).toContainText("limit twice");
  await page.getByText("Missing configuration default").click();
  await expect(page.getByText(/config.py:12/)).toBeVisible();
  await expect(page.getByText(/Unverified candidates/)).toBeVisible();
  await expect(page.locator(".audit-tabs,.finding")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Export" })).toHaveCount(0);
});
test("showcase, evidence, graph, calibration, chat and exports", async ({
  page,
}) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(base);
  await expect(page.locator(".repo").first()).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  if (process.env.CAPTURE)
    await page.screenshot({ path: "../docs/launcher.png" });
  await page.getByRole("link", { name: /honojs/ }).click();
  await expect(page.locator(".finding")).toHaveCount(3, { timeout: 25000 });
  if (process.env.CAPTURE) await page.screenshot({ path: "../docs/audit.png" });
  await page.getByLabel("Search findings").fill("options");
  await expect(page.locator(".finding")).toHaveCount(1);
  await page.getByText("Reset", { exact: true }).click();
  await page.getByRole("button", { name: "Inspect code" }).first().click();
  await expect(page.locator(".source-code .cited span").first()).toBeAttached({
    timeout: 30000,
  });
  await page.getByRole("button", { name: "Split" }).click();
  await expect(page.locator(".added").last()).toContainText(
    "await stream.close()",
  );
  await page.getByRole("button", { name: "Deep-dive" }).click();
  await page.getByRole("button", { name: "Explain root cause" }).click();
  await expect(page.locator(".chat section")).toHaveCount(1);
  await page.getByRole("button", { name: "Draft PR comment" }).click();
  await expect(page.locator(".chat section")).toHaveCount(2);
  await page.getByLabel("Branch from").selectOption("");
  await page.getByRole("button", { name: "Trace failure path" }).click();
  await expect(page.locator(".chat section")).toHaveCount(1);
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Evidence graph" }).click();
  await page.locator(".react-flow__node").first().click({ timeout: 30000 });
  await expect(page.getByText("Linked findings")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: /Telemetry/ }).click();
  await expect(page.locator(".recharts-surface").first()).toBeVisible({
    timeout: 30000,
  });
  await page.getByRole("button", { name: "Export" }).click();
  const file = page.waitForEvent("download", { timeout: 15000 });
  await page.getByText("SARIF 2.1.0").click();
  expect((await file).suggestedFilename()).toContain(".sarif");
  expect(errors).toEqual([]);
});
test("upload ZIP in mock mode and recover private history", async ({
  page,
  request,
}) => {
  const health = await (await request.get(base + "/api/health")).json();
  expect(health.mode, "Set MOCK_SUBQ=true before running the upload test").toBe(
    "mock",
  );
  const { execFileSync } = await import("node:child_process");
  const buffer = execFileSync("python", [
    "-c",
    `import io,zipfile,sys
b=io.BytesIO()
with zipfile.ZipFile(b,'w') as z:
 z.writestr('main.py','try:\\n    run()\\nexcept:\\n    pass')
sys.stdout.buffer.write(b.getvalue())`,
  ]);
  await page.goto(base);
  await page.getByRole("button", { name: "Upload ZIP" }).click();
  await page
    .locator("input[type=file]")
    .setInputFiles({ name: "demo.zip", mimeType: "application/zip", buffer });
  const start = page.waitForResponse((r) => r.url().endsWith("/audits/start"), {
    timeout: 30000,
  });
  await page.getByRole("button", { name: "Start audit" }).click();
  const run = await (await start).json();
  // A tiny mock audit may finish before the client mounts. The SSE endpoint
  // supports both active subscribers and replay of the terminal event.
  const events = await page.request.get(
    `${base}/api/audits/${run.run_id}/stream`,
  );
  expect(events.headers()["content-type"]).toContain("text/event-stream");
  expect(events.headers()["content-encoding"]).toBe("identity");
  expect(await events.text()).toContain("event: audit_completed");
  await expect(page.locator(".finding")).toHaveCount(1, { timeout: 25000 });
  await page.getByRole("button", { name: /Telemetry/ }).click();
  await expect(page.getByRole("log")).toContainText("Audit complete.");
  const log = page.waitForEvent("download");
  await page.getByRole("button", { name: "Save log" }).click();
  const saved = await log;
  expect(saved.suggestedFilename()).toBe(`repoxray-${run.run_id}.log`);
  const { readFileSync } = await import("node:fs");
  const text = readFileSync(await saved.path(), "utf8");
  expect(text).toContain("Packed 1 file");
  expect(text).toContain("Scored 1/1");
  expect(text).not.toContain("run()");
  await page.getByRole("link", { name: "History" }).click();
  await page.locator(".repo").first().click();
  await expect(page.locator(".finding")).toContainText(
    "Bare exception handler",
  );
});

test("blocked SSE falls back to polling and shows cancellation on mobile", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const id = "progress-fixture";
  let cancelled = false;
  const snapshot = () => ({
    status: cancelled ? "error" : "running",
    elapsed: 100,
    updated: 15,
    version: 3,
    stages: {
      pack: { start: 0, end: 1, status: "done" },
      judge: {
        start: 12,
        status: "running",
        detail: "Waiting for model output.",
      },
    },
    counts: { total: 20, scanned: 20 },
    eta: { low: 12, high: 40, basis: "Observed pass times" },
    logs: [
      {
        at: new Date().toISOString(),
        seq: 1,
        elapsed: 1,
        stage: "pack",
        message: "Packed 20 files.",
      },
    ],
  });
  await page.route(`**/api/runs/${id}`, (route) =>
    route.fulfill({
      json: {
        run_id: id,
        repo: "demo",
        mode: "mock",
        status: snapshot().status,
        progress: snapshot(),
        error: cancelled ? "Audit cancelled." : undefined,
      },
    }),
  );
  await page.route(`**/api/audits/${id}/stream`, (route) => route.abort());
  await page.route(`**/api/audits/${id}/progress`, (route) =>
    route.fulfill({ json: snapshot() }),
  );
  await page.route(`**/api/audits/${id}/cancel`, (route) => {
    cancelled = true;
    return route.fulfill({ json: { status: "cancelling" } });
  });
  await page.goto(`${base}/audit/${id}`);
  await expect(page.getByText("Status polling")).toBeVisible();
  await expect(page.locator(".notice")).toContainText("No new stage output");
  await expect(page.locator(".run-stats")).toContainText("12s – 40s");
  await expect(page.getByRole("log")).toContainText("Packed 20 files.");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  page.once("dialog", (dialog) => dialog.accept());
  await page.getByRole("button", { name: "Cancel audit" }).click();
  await expect(
    page.getByRole("alert").filter({ hasText: "Audit cancelled." }),
  ).toBeVisible({ timeout: 10000 });
  await expect(page.getByRole("log")).toContainText("Packed 20 files.");
});
