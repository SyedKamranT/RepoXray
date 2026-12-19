import asyncio
import json
import random
import time
from collections import deque
from contextlib import asynccontextmanager

import httpx
from openai import APIStatusError, AsyncOpenAI

from .config import BASE, IN_FLIGHT, SAVANT, SNAP, WARM
from .repo_packer import count


class ProviderError(Exception):
    pass


class OutputLimit(ProviderError):
    """Only this specific incomplete reason is safe to retry as a shorter review."""

    def __init__(self, usage):
        super().__init__("Savant reached the shared reasoning and answer limit.")
        self.usage = usage


def token_usage(resp):
    u = getattr(resp, "usage", None)
    return dict(
        input_tokens=getattr(u, "input_tokens", 0) or 0,
        output_tokens=getattr(u, "output_tokens", 0) or 0,
        cached_tokens=getattr(getattr(u, "input_tokens_details", None), "cached_tokens", 0) or 0,
        reasoning_tokens=getattr(getattr(u, "output_tokens_details", None), "reasoning_tokens", 0) or 0,
    )


class Budget:
    """Shared rolling minute reservations and in-flight admission, in one lock."""

    def __init__(self, concurrency=10, cap=IN_FLIGHT, rpm=250, inputs=5_000_000, outputs=500_000):
        self.condition = asyncio.Condition()
        self.concurrency, self.cap, self.rpm, self.inputs, self.outputs = (
            concurrency,
            cap,
            rpm,
            inputs,
            outputs,
        )
        self.in_flight = 0
        self.active = 0
        self.window = deque()

    @asynccontextmanager
    async def reserve(self, n, out=0, notify=None):
        if not 0 < n <= min(self.cap, self.inputs) or not 0 <= out <= self.outputs:
            raise ProviderError("Request exceeds model budget.")
        announced = False
        async with self.condition:
            while True:
                now = time.monotonic()
                while self.window and self.window[0][0] <= now - 60:
                    self.window.popleft()
                if (
                    self.active < self.concurrency
                    and self.in_flight + n <= self.cap
                    and len(self.window) < self.rpm
                    and sum(x[1] for x in self.window) + n <= self.inputs
                    and sum(x[2] for x in self.window) + out <= self.outputs
                ):
                    self.in_flight += n
                    self.active += 1
                    self.window.append((now, n, out))
                    break
                timeout = self.window[0][0] + 60 - now if self.window else None
                if notify and not announced:
                    inflight = self.active >= self.concurrency or self.in_flight + n > self.cap
                    await notify(
                        "Waiting for an in-flight request slot."
                        if inflight
                        else f"Token or request quota reserved. Rechecking in {timeout:.0f}s.",
                        None if inflight else timeout,
                    )
                    announced = True
                try:
                    await asyncio.wait_for(self.condition.wait(), timeout)
                except TimeoutError:
                    announced = False
        try:
            yield
        finally:
            async with self.condition:
                self.in_flight -= n
                self.active -= 1
                self.condition.notify_all()


savant_budget = Budget()
snap_budget = Budget(16, 6_000_000, 1200, 6_000_000, 0)


async def specialists(tokens, run, *, warm=False):
    # If even two bare snapshots cannot fit, avoid charging the next review's
    # deadline for the entire preceding pass or starting it during a retry.
    if 2 * tokens > IN_FLIGHT:
        return [await run(i) for i in range(3)]
    first = [await run(0)] if warm or tokens > WARM else []
    async with asyncio.TaskGroup() as group:
        tasks = [group.create_task(run(i)) for i in range(len(first), 3)]
    return first + [t.result() for t in tasks]


async def retry(call, notify=None):
    for attempt in range(6):
        try:
            return await call()
        except (APIStatusError, httpx.HTTPStatusError) as exc:
            status = exc.response.status_code
            if (status != 429 and not 500 <= status < 600) or attempt == 5:
                raise
            delay = min(30.0, 2**attempt * 0.8) + random.uniform(0.1, 0.9)
            if notify:
                await notify(f"SubQ HTTP {status} · retry {attempt + 2}/6 in {delay:.1f}s.", delay)
            await asyncio.sleep(delay)


class SubQEngine:
    def __init__(self, api_key):
        self.client = AsyncOpenAI(
            base_url=BASE,
            api_key=api_key,
            timeout=360,
            max_retries=0,
            http_client=httpx.AsyncClient(timeout=360, follow_redirects=False),
        )
        self.http = httpx.AsyncClient(
            base_url=BASE, headers={"Authorization": f"Bearer {api_key}"}, timeout=60
        )

    async def close(self):
        await self.client.close()
        await self.http.aclose()

    async def analyze_long_context(
        self,
        *,
        instructions,
        user_input,
        cache_key,
        previous_response_id=None,
        json_schema=None,
        schema_name="pass_findings",
        max_output_tokens=32768,
        reasoning_effort="high",
        history_tokens=0,
        progress=None,
        notify=None,
        on_text=None,
    ):
        if reasoning_effort not in ("low", "high", "max"):
            raise ValueError("Unsupported Savant reasoning effort.")
        kwargs = dict(
            model=SAVANT,
            input=user_input,
            instructions=instructions,
            prompt_cache_key=cache_key,
            reasoning={"effort": reasoning_effort},
            max_output_tokens=max_output_tokens,
            stream=True,
        )
        if previous_response_id:
            kwargs["previous_response_id"] = previous_response_id
        if json_schema:
            kwargs["text"] = {
                "format": dict(type="json_schema", name=schema_name, strict=True, schema=json_schema)
            }
        if notify:
            await notify("Checking request size and token budget.")
        n = (
            history_tokens
            + await asyncio.to_thread(count, user_input)
            + count(instructions + json.dumps(json_schema))
            + 256
        )
        if n + max_output_tokens >= 3_950_000:
            raise ProviderError("Context budget exhausted. Start a new branch or reduce the repository.")

        # The provider spends part of the output allowance reasoning. A full
        # 65k-token response can run well beyond the old 15 minute deadline.
        deadline = 1800 if max_output_tokens >= 65536 else 900

        async def call():
            async with savant_budget.reserve(n, max_output_tokens, notify), asyncio.timeout(deadline):
                if notify:
                    await notify(
                        f"Sending {n:,} estimated tokens to Savant 1.4 · "
                        f"{max_output_tokens:,} for reasoning and answer · {reasoning_effort} effort."
                    )
                start = time.monotonic()
                ttft = None
                last = 0
                chars = 0
                stream = await self.client.responses.create(
                    **kwargs, timeout=httpx.Timeout(deadline, connect=30, write=180, pool=60)
                )
                async with stream:
                    if notify:
                        await notify("Savant stream connected. Waiting for model output.")
                    async for event in stream:
                        if (
                            event.type == "response.output_item.added"
                            and getattr(event.item, "type", None) == "reasoning"
                        ):
                            if notify:
                                await notify("Savant is reasoning.")
                        elif event.type == "response.output_text.delta":
                            now = time.monotonic()
                            ttft = ttft or now - start
                            chars += len(event.delta)
                            if on_text:
                                await on_text(event.delta)
                            if progress and now - last > 0.4:
                                await progress(event.type, chars)
                                last = now
                        elif (
                            event.type == "response.output_item.done"
                            and event.item.type == "reasoning"
                            and progress
                        ):
                            await progress(event.type, chars)
                        elif event.type in (
                            "response.completed",
                            "response.incomplete",
                            "response.failed",
                        ):
                            return event.response, ttft
                        elif event.type == "error":
                            raise ProviderError("SubQ interrupted the response.")
            raise ProviderError("Stream ended before completion.")

        try:
            async with asyncio.timeout(3600) as overall:
                resp, ttft = await retry(call, notify)
        except TimeoutError as exc:
            if overall.expired():
                raise ProviderError("Savant exceeded one hour including queue and retry waits.") from exc
            raise ProviderError(
                f"Savant exceeded the {deadline // 60}-minute response deadline. Try a smaller snapshot."
            ) from exc
        if (
            resp.status == "incomplete"
            and getattr(getattr(resp, "incomplete_details", None), "reason", None) == "max_output_tokens"
        ):
            raise OutputLimit(token_usage(resp))
        if resp.status != "completed":
            raise ProviderError("SubQ could not complete the review.")
        messages = [item for item in resp.output if item.type == "message"]
        text = (
            "".join(getattr(c, "text", "") for c in messages[-1].content)
            if messages
            else resp.output_text
        )
        if not text:
            raise ProviderError("SubQ returned no message.")
        return dict(
            response_id=resp.id,
            text=text,
            parsed=json.loads(text) if json_schema else None,
            ttft=ttft,
            usage=token_usage(resp),
        )

    async def score_with_snap(self, *, state, questions, notify=None):
        if not 1 <= len(questions) <= 256:
            raise ValueError("Invalid question count")
        for name, q in questions.items():
            limit = {"choice": 2500, "score": 10, "noul": 2}[q["type"]]
            if not 1 <= len(name) <= 100 or not 2 <= len(q["criteria"]) <= limit:
                raise ValueError("Invalid question")
        body = dict(model=SNAP, state=state, questions=questions)
        n = count(json.dumps(body, ensure_ascii=False))
        if n > 120000:
            raise ProviderError("Calibration context is too large.")

        async def call():
            async with snap_budget.reserve(n, notify=notify):
                r = await self.http.post("/systemone", json=body)
                r.raise_for_status()
                return r.json()

        return await retry(call, notify)
