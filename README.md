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

ZIP and GitHub ingestion still read actual source in mock mode. For a completely local demo, use the bundled snapshots. They contain real source snippets, measured manifest sizes and programmatically verified citations from FastAPI, Hono and Gin. **The bundled findings, grades, votes, model telemetry and scores are illustrative.** See [source notices](data/snapshots/NOTICE.md). Saved snapshots use local investigation presets; free-form chat needs an active live run.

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
uv run python scripts/precompute_showcase.py --repo https://github.com/octocat/Hello-World --out ../data/snapshots/hello-world.json
```

Replace the URL and filename for your own project. Optional: `--branch main`. This command always runs live, even with `MOCK_SUBQ=true`. It refuses to overwrite an existing file. Check publication rights, excerpts and metadata before sharing. Restart the API to load new JSON files. Cited ranges include up to 60 lines on either side. Related paths without line citations include the start of each file. Server history IDs are excluded.

## Architecture

```mermaid
flowchart LR
  UI[Next.js] -->|GitHub / ZIP| API[FastAPI]
  API --> Pack[Numbered snapshot]
  Pack --> Config[Configuration]
  Pack --> Logic[Concurrency and logic]
  Pack --> Contracts[Contract drift]
  Config & Logic & Contracts --> Judge[Savant judge]
  Pack --> Judge
  Judge --> Verify[Python evidence checks]
  Verify --> Snap[Snap per finding]
  Snap --> DB[(SQLite WAL)]
  DB --> API
  Gallery[Read-only JSON] --> API
  API -->|SSE and reports| UI
  UI -->|Question| Branch[Finding-specific response chain]
  Branch --> DB
```

“Single-pass” describes the context each reviewer sees. A successful live audit normally makes **four Savant calls** plus one Snap request per surviving finding. Retries can consume additional allowance. All four requests begin with identical repository text and share `repoxray:<run_id>` as `prompt_cache_key`. Different system instructions and provider caching rules may affect reuse. Reported cached tokens come from usage. The first full-context Investigator question references the judge response. Subsequent questions may fork from any saved turn on that finding.

- GitHub input uses HTTPS, a strict host/path allowlist, public IP validation, redirect suppression, isolated Git configuration, a 45-second clone deadline and a monitored 150 MiB ceiling. The monitor can observe transient overshoot; use a filesystem quota for a hard deployment limit. ZIPs are read in memory without extracting paths, with 50 MiB uploaded, 250 MiB expanded and 30,000-entry limits. Repository code is never run.
- Files are prioritized, numbered and packed in stable path order. `cl100k_base` plus 8% headroom estimates a 3.5M-token snapshot cap. Inspect the manifest for omitted paths. The model's tokenizer can differ. The total estimated request plus reserved output must remain below 3.95M tokens.
- `subq-savant-1.4` shares its output allowance between reasoning and the answer. Specialists reserve 32,768 tokens for snapshots up to 1.4M tokens and 65,536 above that. The judge reserves 65,536. Response deadlines are 15 and 30 minutes respectively, starting after admission. Queueing and HTTP retries have a combined one-hour limit per attempt.
- A shared condition enforces 10 requests in flight and 4.5M concurrent input tokens. Above 1.4M tokens the first reviewer warms the cache before the other two schedule. Above 2.25M the three reviewers run sequentially. Rolling limits also enforce 250 requests, 5M input and 500K output tokens per minute. Conservative reservations can delay large jobs by several minutes. The SSE stream carries progress and heartbeats, without raw model reasoning.
- On [output truncation](https://docs.subq.ai/endpoints/responses-api/#token-limits) (`incomplete` with reason `max_output_tokens`), the affected reviewer or judge retries once from the same input with low reasoning effort, a concise response request and a 65,536-token allowance. Truncated attempts contribute reported usage to telemetry. The app discards incomplete JSON. If the retry also hits its limit, the error page lists unverified candidate summaries from completed specialists when available. There is no grade or export for an incomplete audit. Older failed audits have no saved candidates. A new audit starts from scratch.
- `subq-snap-1.3` receives compact snippets and up to 40 lines of context on each side, capped at 120K estimated tokens. The app limits Snap to 16 parallel calls, 1,200 RPM and 6M input tokens per minute. HTTP 429, 500, 502, 503, 504 and 529 trigger bounded exponential backoff with jitter, up to six attempts.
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
| GET | `/api/runs/{id}/export/{format}` | `sarif`, `markdown`, `patch`, `json` |

The patch exporter checks paths and original hunk lines and omits unverified or malformed changes. Review all generated patches and run `git apply --check` in the matching checkout before applying. Overlapping edits may conflict. SARIF keeps unverified reports as notes without fabricated locations.

## Verification

```powershell
# From backend/
uv run pytest -q
uv run ruff check app scripts tests
```

```powershell
# From frontend/, with the local mock API and UI running
npm.cmd run check
npm.cmd run build
npx.cmd playwright install chromium
npm.cmd test
```

The browser tests require `python` on PATH to construct a ZIP. Set `TEST_CHROME=1` to use installed Chrome, `CAPTURE=1` to refresh screenshots or `TEST_URL` to change the target. The upload test checks for mock mode before submitting code.

## Deploy

### Docker Compose

From `repoxray/`, run `docker compose up --build` for key-free showcase mode. For a local live instance using the existing parent environment file:

```powershell
docker compose --env-file ../.env up --build
```

Compose builds the API from the project root, mounts snapshots read-only and persists SQLite in the `audits` volume. The frontend proxies to `backend:8000`. Review firewall, allowed origins and host binding before exposing the app.

### Render or Fly.io backend

Use `repoxray/` as the build context and `backend/Dockerfile` as the Dockerfile. Run one instance with one Uvicorn worker on port 8000. Set health checks to `/api/health`. Mount a writable persistent disk at `/srv/history` for UID 10001 or set `REPOXRAY_DB` to a path on a writable volume. Keep snapshots in the image or mount them at `/srv/data/snapshots`. On Fly, set `internal_port = 8000` and keep the machine running during audits. On Render, use a Docker Web Service with a persistent disk. Allow outbound HTTPS to GitHub and SubQ. Budget several GiB of RAM for large repositories.

### Vercel frontend

Set the Vercel project root to `repoxray/frontend` and use `npm run build`. Set `BACKEND_URL` at build time to the HTTPS API origin, without a trailing slash. Set `CORS_ORIGINS` on the API to the exact HTTPS frontend origin. For large uploads and long-lived calls, assign same-site domains such as `app.example.org` and `api.example.org` and set `NEXT_PUBLIC_API_URL=https://api.example.org` at build time to bypass proxy limits. Avoid unrelated domains for direct access: the HttpOnly session uses `SameSite=Lax`. Disable response buffering for SSE and allow long timeouts. Never set a public key variable.

### Operational boundaries

Use showcase mode on a public portfolio. Before enabling a shared server key, add authentication, per-user quotas and request limits at the gateway. A browser session cookie isolates history; anyone able to call the public live start endpoint can consume the server's model allowance. Preserve TLS, avoid request body/header logging, and restrict access to the database. User keys are held in tab memory and request scope. SQLite stores findings, source excerpts and conversations until the operator removes the data. Configure a retention policy. Clearing cookies loses access to private history.

The in-memory schedule and 1,024-event SSE replay buffer are process-local. The stream accepts `Last-Event-ID` and sends full progress snapshots on reconnect. Serve `/api/audits/*/stream` without compression or proxy buffering; the API sets `Content-Encoding: identity`, `Cache-Control: private, no-store, no-transform` and `X-Accel-Buffering: no`. Restarts mark interrupted runs failed. Multiple workers need a shared queue, event bus and distributed rate limiter.

## Screenshots

The launcher adapts [React Bits](THIRD_PARTY.md) animations and Sound Lab cues. Use the pause button to freeze the background or turn on reduced motion in your operating system. Sound effects are off by default. The speaker button saves your preference in this browser.

![Repository launcher](docs/launcher.png)
![Audit workspace](docs/audit.png)
