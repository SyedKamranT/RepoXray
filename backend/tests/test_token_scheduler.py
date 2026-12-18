import asyncio

import pytest

from app.subq_client import Budget, specialists


@pytest.mark.parametrize("n,peak", [(1400000, 3), (1900000, 2), (3100000, 1)])
async def test_schedule(n, peak):
    budget = Budget(inputs=20_000_000)
    seen = []

    async def run(i):
        async with budget.reserve(n):
            seen.append((i, budget.active))
            assert budget.in_flight <= 4500000
            await asyncio.sleep(0.01)
            seen.append((i, 0))
            return i

    assert await specialists(n, run) == [0, 1, 2]
    assert max(x[1] for x in seen) == peak
    if n > 1400000:
        assert seen[:2] == [(0, 1), (0, 0)]
    assert not budget.in_flight
