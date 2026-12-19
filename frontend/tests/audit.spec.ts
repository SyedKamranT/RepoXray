import { test, expect } from "@playwright/test";
import type { Run, Summary } from "../src/lib/types";

const base = process.env.TEST_URL || "http://localhost:3000";
test.use({
  viewport: { width: 1440, height: 944 },
  launchOptions: process.env.TEST_CHROME ? { channel: "chrome" } : {},
});
test.setTimeout(120000);
test.beforeEach(({ page }) => {
  page.setDefaultTimeout(15000);
});
test("motion, spotlight and opt-in sound controls", async ({ page }) => {
  await page.addInitScript(() => {
    const original = AudioContext.prototype.createOscillator;
    AudioContext.prototype.createOscillator = function () {
      document.documentElement.dataset.tones = String(
        Number(document.documentElement.dataset.tones || 0) + 1,
      );
      return original.call(this);
    };
  });
  await page.goto(base);
  const sound = page.getByRole("button", { name: "Sound effects" });
  await expect(sound).toHaveAttribute("aria-pressed", "false");
  const canvas = page.locator(".scan-field");
  const pixels = () =>
    canvas.evaluate((node) => (node as HTMLCanvasElement).toDataURL());
  await page.locator(".repo").first().hover();
  await expect
    .poll(() =>
      page
        .locator(".repo")
        .first()
        .evaluate((el) => el.style.getPropertyValue("--light-x")),
    )
    .toMatch(/px/);
  await page.getByRole("button", { name: "Pause background" }).click();
  const still = await pixels();
  await expect(page.locator("html")).not.toHaveAttribute("data-tones", /.+/);
  await sound.click();
  await expect(page.locator("html")).toHaveAttribute("data-tones", "2");
  expect((await pixels()) === still).toBe(true);
  await page.getByRole("button", { name: "Resume background" }).click();
  await expect.poll(async () => (await pixels()) !== still).toBe(true);
  await page.reload();
  await expect(sound).toHaveAttribute("aria-pressed", "true");
  await sound.click();
  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(page.locator(".motion-toggle")).toBeHidden();
  await page.setViewportSize({ width: 320, height: 780 });
  await expect(page.locator(".hero h1 span").first()).toHaveCSS(
    "animation-name",
    "none",
  );
  expect(
    await page.locator(".top").evaluate((n) => n.scrollWidth <= n.clientWidth),
  ).toBe(true);
  await page.getByRole("button", { name: "Upload ZIP" }).click();
  await expect(page.locator("html")).not.toHaveAttribute("data-tones", /.+/);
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
test("Investigator streams quick replies, isolates full context and handles stop", async ({
  page,
}) => {
  const requests: Array<{ scope: string; parent_response_id: string | null }> =
    [];
  const [example]: Summary[] = await (
    await page.request.get(`${base}/api/showcase`)
  ).json();
  await page.route(`**/api/runs/${example.run_id}`, async (route) => {
    const res = await route.fetch();
    const run = await res.json();
    await route.fulfill({
      json: {
        ...run,
        mode: "live",
        showcase: false,
        manifest: { ...run.manifest, tokens: 3499553 },
      },
    });
  });
  await page.route(
    `**/api/runs/${example.run_id}/findings/*/investigate`,
    async (route) => {
      if (route.request().method() === "GET")
        return route.fulfill({ json: [] });
      const q = route.request().postDataJSON();
      requests.push(q);
      if (requests.length === 3)
        return route.fulfill({
          status: 409,
          json: { detail: "Start a new branch." },
        });
      if (requests.length === 4)
        return route.fulfill({
          contentType: "text/event-stream",
          body: 'data: {"type":"heartbeat"}\r\n\r\n',
        });
      if (requests.length === 5) return;
      const turn = {
        ...q,
        answer_markdown: "**Ready**",
        elapsed: 2.1,
        response_id: `id${requests.length}`,
      };
      await route.fulfill({
        contentType: "text/event-stream",
        body: [
          { type: "status", message: "Reasoning" },
          { type: "text", text: "Ready" },
          { type: "complete", turn },
        ]
          .map((data) => `data: ${JSON.stringify(data)}\r\n\r\n`)
          .join(""),
      });
    },
  );
  await page.goto(`${base}/audit/${example.run_id}`);
  await page.getByRole("button", { name: "Deep-dive" }).first().click();
  const ask = page.getByRole("button", { name: "Explain root cause" });
  await ask.click();
  await expect(page.locator(".chat strong")).toHaveText("Ready");
  await ask.click();
  await expect(page.locator(".chat section")).toHaveCount(2);
  await page.getByRole("button", { name: "Full audit" }).click();
  await expect(page.locator(".chat section")).toHaveCount(0);
  await ask.click();
  await expect(page.locator(".drawer .notice")).toContainText(
    "Start a new branch",
  );
  expect(requests.map((q) => [q.scope, q.parent_response_id])).toEqual([
    ["finding", null],
    ["finding", "id1"],
    ["full", null],
  ]);
  await ask.click();
  await expect(page.locator(".drawer .notice")).toContainText(
    "stream closed early",
  );
  await ask.click();
  await expect(page.locator(".investigator-progress time")).toHaveText("0:01");
  await page.getByRole("button", { name: "Stop" }).click();
  await expect(page.locator(".drawer .notice")).toContainText("Stopped");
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
    await page.screenshot({
      path: "../docs/launcher.png",
      animations: "disabled",
    });
  const gallery: Summary[] = await (
    await page.request.get(`${base}/api/showcase`)
  ).json();
  const reports: Run[] = await Promise.all(
    gallery.map(async (s) =>
      (await page.request.get(`${base}/api/runs/${s.run_id}`)).json(),
    ),
  );
  const report = reports.find((r) =>
    r.findings.some((f) => f.fix_diff.includes("\n+") && f.evidence_verified),
  )!;
  expect(report).toBeDefined();
  const target = report.findings.find(
    (f) => f.fix_diff.includes("\n+") && f.evidence_verified,
  )!;
  await page.locator(`a[href="/audit/${report.run_id}"]`).click();
  await expect(page.locator(".finding")).toHaveCount(report.findings.length, {
    timeout: 25000,
  });
  if (process.env.CAPTURE)
    await page.screenshot({
      path: "../docs/audit.png",
      animations: "disabled",
    });
  await page.getByLabel("Search findings").fill(target.title);
  await expect(page.locator(".finding")).toHaveCount(1);
  await page.getByText("Reset", { exact: true }).click();
  await page
    .locator(".finding")
    .filter({ hasText: target.title })
    .getByRole("button", { name: "Inspect code" })
    .click();
  await expect(page.locator(".source-code .cited span").first()).toBeAttached({
    timeout: 30000,
  });
  await page.getByRole("button", { name: "Split" }).click();
  await expect(page.locator(".added").last()).toContainText(
    target.fix_diff
      .split("\n")
      .filter((s) => s.startsWith("+"))
      .at(-1)!,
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
test("saved live gallery: graph modes, validated YAML download and measured ablation", async ({
  page,
  request,
}) => {
  const health = await (await request.get(`${base}/api/health`)).json();
  if (process.env.KEY_FREE)
    expect(health).toEqual({ mode: "showcase_only", key_configured: false });
  const gallery: Summary[] = await (
    await request.get(`${base}/api/showcase`)
  ).json();
  expect(gallery).toHaveLength(3);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  for (const item of gallery) {
    expect(item.mode).toBe("live");
    const run: Run = await (
      await request.get(`${base}/api/runs/${item.run_id}`)
    ).json();
    const rules = Object.entries(run.semgrep_rules ?? {}).filter(
      ([, r]) => r.validation_method,
    );
    expect(rules.length).toBeGreaterThanOrEqual(3);
    const [id, rule] = rules[0];
    const path = `${base}/audit/${run.run_id}`;
    await page.goto(`${path}?view=code&finding=${id}`);
    await expect(page.locator(".source-code .cited span").first()).toBeAttached(
      { timeout: 30000 },
    );
    await page
      .getByRole("button", { name: "Compile CI Rule (Semgrep)" })
      .click();
    await expect(page.locator(".rule-view")).toContainText("VALIDATED");
    await expect(page.locator(".rule-view .source-code")).toContainText(
      rule.rule_id,
    );
    await expect(
      page.locator(".rule-view .source-code span").first(),
    ).toBeAttached();
    const res = await request.post(
      `${base}/api/runs/${run.run_id}/findings/${id}/semgrep`,
    );
    expect((await res.json()).yaml_content).toBe(rule.yaml_content);
    await page.getByRole("button", { name: "Export" }).click();
    const download = page.waitForEvent("download");
    await page.getByText("Semgrep Rules (.yml)", { exact: true }).click();
    const file = await download;
    expect(file.suggestedFilename()).toBe("repoxray-rules.yml");
    const { readFile } = await import("node:fs/promises");
    const yaml = await readFile(await file.path(), "utf8");
    const ids = Array.from(yaml.matchAll(/^- id: (.+)$/gm), (m) => m[1]);
    expect(ids.sort()).toEqual(rules.map(([, r]) => r.rule_id).sort());
    await page.getByRole("button", { name: "Evidence graph" }).click();
    const focus = page.getByLabel("Focus graph on finding");
    await expect(focus).not.toHaveValue("");
    await focus.selectOption(id);
    await expect(focus).toHaveValue(id);
    await page.getByRole("button", { name: "All Edges", exact: true }).click();
    await expect(page.locator(".graph-key")).toContainText(
      `${run.dependency_edges.length} edges`,
    );
    await expect(
      page.locator(".edge-static_import,.edge-both").first(),
    ).toBeAttached();
    await expect(
      page.locator(".edge-finding_trace,.edge-both").first(),
    ).toBeAttached();
    const pager = page.getByLabel("Edge page");
    const lastPage = Math.ceil(run.dependency_edges.length / 8) - 1;
    await pager.selectOption(String(lastPage));
    await expect(page.locator(".react-flow__edge")).toHaveCount(
      run.dependency_edges.length - lastPage * 8,
    );
    await expect(
      page.getByRole("button", { name: "Next", exact: true }),
    ).toBeDisabled();
    await page.getByRole("button", { name: "Finding Traces Only" }).click();
    await expect(
      page.locator(".edge-finding_trace,.edge-both").first(),
    ).toBeAttached();
    await expect(page.locator(".edge-static_import")).toHaveCount(0);
    await page.getByRole("button", { name: "Static + Findings" }).click();
    await page.getByRole("button", { name: /Telemetry/ }).click();
    await expect(page.locator(".ablation")).toContainText("Empirical Ablation");
    await expect(
      page.locator(".ablation tbody tr").first().locator("td"),
    ).toHaveText([
      "Findings",
      String(run.ablation_metrics!.baseline_finding_count),
      String(run.findings.length),
    ]);
    await expect(
      page.locator(".ablation .recharts-surface").first(),
    ).toBeVisible();
  }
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
