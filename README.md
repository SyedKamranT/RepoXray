# RepoXray

RepoXray reviews a single numbered repository snapshot with three independent specialists, then compares their findings against the source. A Python verifier checks the cited lines. A separate model estimates confidence, impact, effort and urgency.

The specialists cover **defensive configuration, runtime correctness and concurrency, and architectural contracts**. The Investigator explains ordinary failures, suggests fixes, writes regression tests and drafts PR comments. Exploit discovery and attack instructions are outside this implementation.

## Run locally

Use Python 3.11+ with [uv](https://docs.astral.sh/uv/), Git, Node.js 22+ and npm. Run the following from `repoxray/` in two PowerShell terminals. The first tokenization downloads `cl100k_base` if absent. The Docker build preloads this cache.

```powershell
# Terminal 1: FastAPI, local mock runs
cd backend
uv sync --locked
$env:MOCK_SUBQ = "true"
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

```powershell
# Terminal 2: Next.js with a same-origin /api proxy
cd frontend
npm.cmd ci
npm.cmd run dev
```

Open [localhost:3000](http://localhost:3000). The [API health endpoint](http://localhost:3000/api/health) reports the mode and whether a key exists. The API reference is at [localhost:8000/docs](http://localhost:8000/docs).

### Live review

The backend reads `SUBQ_API_KEY` from the process, `repoxray/.env`, then the workspace's parent `.env`, in that order. An explicitly empty value takes precedence. Keep this key out of frontend variables. Stop the mock API with Ctrl+C before restarting on the same port. From `repoxray/backend`:

```powershell
$env:MOCK_SUBQ = "false"
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Refresh the launcher. Submit a public GitHub HTTPS URL, optionally with a branch, or drop a ZIP into the input panel. Only submit code you have permission to review. Live audits send source to SubQ. Review [SubQ data retention](https://docs.subq.ai/markdown/using-the-api/data-retention.md) and strip credentials before upload.

| Mode | How to enable | Behavior |
| --- | --- | --- |
| `mock` | `MOCK_SUBQ=true` | Real packing, deterministic example results and local investigation presets. No inference. |
| `showcase_only` | No configured key, mock off | Gallery and exports work immediately. A supplied key permits an individual live run. |
| `live` | Configured key, mock off | Server credential or an explicit `X-SubQ-API-Key` for that run. |

ZIP and GitHub ingestion still read actual source in mock mode. The gallery loads saved live reviews of p-queue, Gin and Rich without a key. See [source notices](data/snapshots/NOTICE.md). Saved snapshots use local investigation presets; free-form chat needs an active live run.

## Measured benchmarks

Each row pairs one combined Savant review with three independent specialist calls, a consensus judge and Snap calibration on exactly the same packed commit. Consensus ran first. The three consensus jobs shared a rate limiter. TTFT measures time from the first specialist’s request to its first text delta, including model reasoning. Cache shows the share of Savant input tokens served from cache across the consensus passes.

| Repository @ commit | Packed tokens | Cache | TTFT | Findings (1 / consensus) | Judge rejected | Verified (1 / consensus) | Static / trace / both | CI rules | Est. USD (1 / consensus) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| sindresorhus/p-queue @ `7f272ab` | 128,862 | 74.1% | 98.17s | 5 / 10 | 0 (0.0%) | 100.0% / 100.0% | 22 / 3 / 4 | 3 | $0.031456 / $0.080238 |
| gin-gonic/gin @ `c46982b` | 386,604 | 74.6% | 96.05s | 10 / 14 | 1 (5.26%) | 100.0% / 92.9% | 245 / 12 / 0 | 4 | $0.032971 / $0.090245 |
| Textualize/rich @ `7d14833` | 1,733,923 | 74.9% | 273.03s | 24 / 17 | 0 (0.0%) | 58.3% / 100.0% | 715 / 9 / 11 | 3 | $0.186026 / $0.269534 |

| Repository | Included files | Specialist candidates | Human review flags | Wall time, seconds (1 / consensus) | Cached baseline tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| p-queue | 26 | 11 | 5 | 692.844 / 897.640 | 125,184 |
| Gin | 127 | 19 | 6 | 613.531 / 684.156 | 377,344 |
| Rich | 523 | 22 | 9 | 638.296 / 1,501.312 | 0 |

No files were lost to the token cap. Each baseline used the corresponding consensus cache key. The p-queue and Gin baselines ran with a 65,536-token output allowance and reused cached input. Rich’s first baseline exhausted that allowance. Its completed run used a 131,072-token allowance at the same high reasoning effort and reported no cached tokens. Wall times include scheduling and provider latency after packing. Baseline times and costs cover the completed calls only; the interrupted and truncated attempts are excluded.

Run `uv run python scripts/verify_snapshots.py --table` from `backend/` to regenerate the first table. Edge categories are mutually exclusive. “Rejected” counts entries in the judge’s rejection log; the rate divides that count by raw candidates. Merges and rejections are different operations. The judge’s decisions have no independent ground truth. Verification checks the cited text only. One pair per repository cannot establish comparative precision or recall. Cost uses the estimates below, excluding baseline and CI compilation from the consensus total.

Gin RX-09 remains unverified: the excerpt spans `context.go:647–658`, one line longer than the judge’s range. It is flagged for human review and excluded from patches and CI compilation.

Across these commits, 40 of 41 consensus citations verified. The release checks reproduced 997 static imports, matched 104 saved source windows to 64 files, and ran all 10 executable rules with Semgrep CE 1.190.0. Two additional results needed manual review and stay out of the YAML downloads. All 18 proposed patches passed `git apply --check`, individually and in their repository bundles. Seven Rich patches required unchanged context from the pinned source around the proposed edits. Patch applicability does not establish that a fix is correct.

### Watching an audit

The pipeline shows seven stages with separate timers. The three specialists can run together. A stage count measures completed steps; each step can take a different amount of time. After packing, the estimated time remaining starts from snapshot size and updates with observed specialist runtimes. Model load, retries and queue waits can push a run outside that range.

**Live activity** shows timestamps, clone and file counts, model connection and response milestones, retries, verification and scoring. A server heartbeat arrives about every three seconds during quiet periods. The UI shows time since the last server update separately from time since the last stage output. If the stream is interrupted, the browser checks the progress endpoint automatically. Reload the same tab or reopen the run from History using the same browser and hostname. `localhost` and `127.0.0.1` have separate cookies.

**Save log** downloads the most recent 160 activity entries with UTC timestamps and elapsed seconds. Repeated file and text counters are grouped. The log excludes source contents, raw model replies and API keys. Completed runs made with this version retain the log under **Telemetry & judge log**. Failed and cancelled runs show it alongside the error. Cancelling stops local processing; requests already submitted may count toward provider usage. A server restart interrupts running jobs.

![Live progress on octocat/Hello-World](docs/progress.png)

### Deep-dive on a finding

Open **Deep-dive** and choose a preset or send a question. **Quick · finding** uses the saved finding and bounded excerpts from up to four files with low reasoning effort. It defaults on for new conversations on snapshots over 1.4M estimated tokens. For cross-file questions, **Full audit** continues from the judge with high reasoning effort. On large runs this can take minutes. Switching scope starts a new branch; older replies remain available under **Branch from**.

The drawer shows elapsed time, live model status, and answer text. Only a complete answer is saved. Keep the drawer open until it finishes. **Stop** or closing the drawer disconnects the request. Already submitted work may consume provider allowance. If full history expires, start a new Quick branch using the saved evidence. Mock and showcase runs use local presets.

### Publish a new snapshot

From `repoxray/backend`, with model access enabled:

```powershell
uv run python scripts/precompute_showcase.py --repo https://github.com/sindresorhus/p-queue --with-ablation --compile-top-semgrep 3 --out ../data/new-review.json
uv run python scripts/run_ablation.py --repo https://github.com/sindresorhus/p-queue --out ../data/paired-review.json
```

These are alternative live commands. Both require mock mode off and a new output path. Use `--branch main` for a branch or repeat `--repo` with an output directory to share one scheduler. To resume interrupted generation, supply the same `--checkpoint-dir` outside the project and the same output filename. The generator checks the commit, manifest and a digest of the packed input before reusing completed steps. Checkpoints contain private response IDs. Delete them after publication.

Review publication rights, excerpts, rule matches and metadata. Place approved JSON in `data/snapshots/`, run `uv run python scripts/verify_snapshots.py` and restart the API. The publication check expects one report per size band (40–150K, 350–900K, 1.4–2.4M), at least 80% verified citations, source windows, usage, a graph, paired metrics and at least three executable rules per report. It rejects secret-like strings and provider history IDs. No pattern scanner can certify the absence of arbitrary secrets.

For an independent source check, put local checkouts at their recorded commits under a single directory, with each folder named after the exact short commit in the table, e.g. `../checkouts/7f272ab/`. With Semgrep CE on `PATH`, run `uv run python scripts/verify_snapshots.py --source-root ../checkouts --table`. This compares every saved source window, regenerates the static imports and runs the exported rules against copies of the cited files. Each rule must match its own cited range without CLI diagnostics. This checks the original examples only; review other matches and add negative tests before enforcing a rule in CI.

### Evidence graph and local CI checks

The graph initially focuses on a linked finding. Choose **All findings** to widen the selection. **All Edges** pages through the complete graph, **Finding Traces Only** shows judge links, and **Static + Findings** adds imports touching cited files. Dashed lines show static imports, severity-colored lines show finding traces, and animated mint lines show both in the same direction. Python uses `ast`, JS/TS uses a relative-import lexer, Go maps local packages to their implementation files, and Rust resolves simple module paths. Dynamic imports, build flags, aliases and macros can make the graph incomplete. A static link indicates a dependency; it cannot establish runtime reachability.

In **Code & diff**, select a verified finding and open **Compile CI Rule (Semgrep)**. On a private run, **Compile with Savant** makes a separate model call from the judge response and saves the result in SQLite. On a gallery run, select a finding labeled **[CI rule]**. The app parses a restricted search-only YAML format and runs `semgrep --validate --config` when Semgrep is on the backend PATH. Without the CLI the badge explicitly reports structural checks only. Confirmation of syntax does not guarantee an accurate match. Manual-only results stay out of exports.

Choose **Export → Semgrep Rules (.yml)**. In a checkout with Semgrep CE installed, review matches locally:

```sh
semgrep --validate --config repoxray-rules.yml
semgrep --config repoxray-rules.yml .
```

Add `--error` to fail CI on matches once the checks have been reviewed. Local checks make no model calls and cost zero model tokens.

## Architecture

```mermaid
flowchart LR
  UI[Next.js] -->|GitHub / ZIP| API[FastAPI]
  API --> Pack[Numbered snapshot / Savant 1.4 / 4M context]
  Pack --> Static[Python AST and JS, Go, Rust imports]
  Pack --> Config[Configuration]
  Pack --> Logic[Concurrency and logic]
  Pack --> Contracts[Contract drift]
  Config & Logic & Contracts --> Judge[Savant judge]
  Pack --> Judge
  Judge --> Verify[Python evidence checks]
  Static & Judge --> Graph[Hybrid evidence graph]
  Verify --> Snap[Snap 1.3 per finding]
  Verify --> Rules[Semgrep CI compiler / YAML and CLI checks]
  Graph & Rules --> DB
  Pack --> Baseline[Optional one-pass baseline]
  Baseline & Snap --> Metrics[Paired ablation]
  Metrics --> DB
  Snap --> DB[(SQLite WAL)]
  DB --> API
  Gallery[Read-only JSON] --> API
  API -->|SSE and reports| UI
  UI -->|Question| Branch[Finding-specific response chain]
  Branch --> DB
```

“Single-pass” describes the context each reviewer sees. A successful live audit normally makes **four Savant calls** plus one Snap request per surviving finding. Retries can consume additional allowance. The four initial requests share the same instructions, byte-identical repository prefix and `repoxray:<run_id>` cache key. Reviewer tasks follow the snapshot. The provider determines reuse; cached tokens come from usage. The first full-context Investigator question references the judge response. Subsequent questions may fork from any saved turn on that finding.

- GitHub input uses HTTPS, a strict host/path allowlist, public IP validation, redirect suppression, isolated Git configuration, a 45-second clone deadline and a monitored 150 MiB ceiling. The monitor can observe transient overshoot; use a filesystem quota for a hard deployment limit. ZIPs are read in memory without extracting paths, with 50 MiB uploaded, 250 MiB expanded and 30,000-entry limits. Repository code is never run.
- Files are prioritized, numbered and packed in stable path order. `cl100k_base` plus 8% headroom estimates a 3.5M-token snapshot cap. Inspect the manifest for omitted paths. The model's tokenizer can differ. The total estimated request plus reserved output must remain below 3.95M tokens.
- `subq-savant-1.4` shares its output allowance between reasoning and the answer. Specialists reserve 32,768 tokens for snapshots up to 1.4M tokens and 65,536 above that. The judge reserves 65,536. Response deadlines are 15 and 30 minutes respectively, starting after admission. Queueing and HTTP retries have a combined one-hour limit per attempt.
- A shared condition enforces 10 requests in flight and 4.5M concurrent input tokens. Live reviews from 15K tokens up, including all snapshots over 1.4M, warm the cache with the first reviewer before the other two schedule. Above 2.25M the three reviewers run sequentially. Rolling limits also enforce 250 requests, 5M input and 500K output tokens per minute. Conservative reservations can delay large jobs by several minutes. The SSE stream carries progress and heartbeats, without raw model reasoning. Showcase generation reserves 65,536 output tokens on each consensus pass and 131,072 on the one-pass baseline. A CI rule gets 32,768 tokens and one retry with 65,536 for invalid or truncated output.
- On [output truncation](https://docs.subq.ai/endpoints/responses-api/#token-limits) (`incomplete` with reason `max_output_tokens`), the affected reviewer or judge retries once from the same input with low reasoning effort, a concise response request and a 65,536-token allowance. Truncated attempts contribute reported usage to telemetry. The app discards incomplete JSON. If the retry also hits its limit, the error page lists unverified candidate summaries from completed specialists when available. There is no grade or export for an incomplete audit. Older failed audits have no saved candidates. A new audit starts from scratch.
- `subq-snap-1.3` receives compact snippets and up to 40 lines of context on each side, capped at 120K estimated tokens. The app limits Snap to 16 parallel calls, 1,200 RPM and 6M input tokens per minute. HTTP 429 and all 5xx statuses including 529 trigger bounded exponential backoff with jitter, up to six attempts.
- An exact match or one differing only in normalized horizontal whitespace passes; the displayed match type distinguishes them. Verification checks citation fidelity. It cannot prove behavior. A probability of 0.35–0.65 inclusive, impact confidence below 0.60, or failed verification triggers human review. Risk blends normalized impact (55%) and defect probability (45%), multiplied by 1, 1.15 or 1.30 for consensus. Verified scores use `90 × blend + 5`; unverified ones use `60 × blend`, clamped to 100.
- Estimated post-preview USD per million tokens: Savant $0.10 uncached input, $0.01 cached, $0.50 output including reasoning; Snap $0.04 input. The `$0.00 Preview` badge assumes free preview pricing. Confirm current plan pricing with SubQ. The estimate covers completed audit calls and reported output-limit usage; follow-up chat, other failed attempts and infrastructure are separate.

## API

Use the same session cookie for all requests in a run. Only showcase runs are globally readable.

| Method | Route | Purpose |
| --- | --- | --- |
| GET | `/api/health`, `/api/showcase`, `/api/runs` | Mode, gallery, recent history |
| POST | `/api/audits/start` | JSON `{"url":"https://github.com/owner/repo","branch":"main"}` or multipart `file` |
| GET | `/api/audits/{id}/stream` | SSE stage, progress, usage, calibration, completion or error |
| GET | `/api/audits/{id}/progress` | Current `progress_snapshot` state or saved progress, scoped to the browser session |
| POST | `/api/audits/{id}/cancel` | Cancel an active run; completed reports are preserved |
| GET | `/api/runs/{id}` | Saved results, snippets, manifest, graph, telemetry |
| GET / POST | `/api/runs/{id}/findings/{finding}/investigate` | Read branches or send `{prompt, preset?, parent_response_id?, scope?}`. Scope is `full` (API default) or `finding`; follow-ups inherit the parent scope. Live requests with `Accept: text/event-stream` receive `status`, `heartbeat`, `text`, `complete` or `error` in the JSON data field. |
| POST | `/api/runs/{id}/findings/{finding}/semgrep` | Retrieve or compile a verified finding’s CI rule. BYO runs require the original key to compile. |
| GET | `/api/runs/{id}/export/{format}` | `sarif`, `markdown`, `patch`, `json`, `semgrep` (compiled rules only) |

The patch exporter checks paths and original hunk lines and omits unverified or malformed changes. Review all generated patches and run `git apply --check` in the matching checkout before applying. Overlapping edits may conflict. SARIF keeps unverified reports as notes without fabricated locations.

## Verification

```powershell
# From backend/
uv run pytest -q -W error
uv run ruff check app scripts tests
uv run python scripts/verify_snapshots.py --table
uv run python scripts/source_archive.py
# Requires a live key, uses provider allowance:
uv run python scripts/smoke_test_live.py
```

```powershell
# From frontend/, with the local mock API and UI running
npm.cmd run check
npm.cmd run build
npx.cmd playwright install chromium
npm.cmd test
```

The browser tests require `python` on PATH to construct a ZIP. Set `TEST_CHROME=1` to use installed Chrome, `CAPTURE=1` to refresh screenshots or `TEST_URL` to change the target. The upload test checks for mock mode before submitting code. For a second run against a key-free backend set `KEY_FREE=1` and use `npm.cmd test -- --grep "saved live gallery"`; this also asserts that no key is configured.

## Deploy

### Docker Compose

From `repoxray/`, run `docker compose up --build` for key-free showcase mode. For a local live instance using the existing parent environment file:

```powershell
docker compose --env-file ../.env up --build
```

Compose builds the API from the project root, mounts snapshots read-only and persists SQLite in the `audits` volume. The frontend proxies to `backend:8000`. Review firewall, allowed origins and host binding before exposing the app.

### Render, Railway or Fly.io backend

1. Connect the repository root as Docker build context and `backend/Dockerfile` as Dockerfile. Run one instance, one worker, port 8000. Set health checks to `/api/health`.
2. Leave `SUBQ_API_KEY` unset and set `MOCK_SUBQ=false`. Set `CORS_ORIGINS` to the exact public frontend origin. Use a writable persistent disk at `/srv/history` for UID 10001 or set `REPOXRAY_DB` to a writable volume path. The image includes the snapshots at `/srv/data/snapshots`.
3. On Render use a Docker Web Service. On Railway set `RAILWAY_DOCKERFILE_PATH=backend/Dockerfile` and route the public domain to port 8000. On Fly set `internal_port = 8000` and disable idle shutdown for live jobs. Allow outbound HTTPS to GitHub and SubQ for BYO audits and budget several GiB of RAM for large runs.
4. Verify `/api/health` returns `showcase_only` with `key_configured: false` and `/api/showcase` lists three reports. For a private live run the user can enter their own key; the UI sends it as `X-SubQ-API-Key` only to the API.

### Vercel frontend

Import the GitHub repository in Vercel, choose `frontend` as Root Directory, select Next.js and use `npm run build`. Set `BACKEND_URL` at build time to the HTTPS API origin without a trailing slash. Deploy and check `/api/health` through Vercel. For large uploads and long-lived calls, assign same-site domains such as `app.example.org` and `api.example.org` and set `NEXT_PUBLIC_API_URL=https://api.example.org` at build time to bypass proxy limits. Avoid unrelated domains for direct access: the HttpOnly session uses `SameSite=Lax`. Disable response buffering for SSE and allow long timeouts. Never set a public key variable.

### Operational boundaries

Use showcase mode on a public portfolio. Before enabling a shared server key, add authentication, per-user quotas and request limits at the gateway. A browser session cookie isolates history; anyone able to call the public live start endpoint can consume the server's model allowance. Preserve TLS, avoid request body/header logging, and restrict access to the database. User keys are held in tab memory and request scope. SQLite stores findings, source excerpts and conversations until the operator removes the data. Configure a retention policy. Clearing cookies loses access to private history.

The in-memory schedule and 1,024-event SSE replay buffer are process-local. The stream accepts `Last-Event-ID` and sends full progress snapshots on reconnect. Serve `/api/audits/*/stream` without compression or proxy buffering; the API sets `Content-Encoding: identity`, `Cache-Control: private, no-store, no-transform` and `X-Accel-Buffering: no`. Restarts mark interrupted runs failed. Multiple workers need a shared queue, event bus and distributed rate limiter.

## Screenshots

The launcher adapts [React Bits](THIRD_PARTY.md) animations and Sound Lab cues. Use the pause button to freeze the background or turn on reduced motion in your operating system. Sound effects are off by default. The speaker button saves your preference in this browser.

![Repository launcher](docs/launcher.png)
![Audit workspace](docs/audit.png)
