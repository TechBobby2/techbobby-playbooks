"""One transfer as a retryable unit of work: the body runs inside BEGIN ... COMMIT."""
from __future__ import annotations

import lockguard


async def transfer(conn, source: int, target: int, amount: int):
    """Debit one row and credit another, rerunning the whole transaction on 40P01 or 40001."""

    async def body(c):
        await c.execute("UPDATE accounts SET balance = balance - $1 WHERE id = $2",
                        amount, source)
        await c.execute("UPDATE accounts SET balance = balance + $1 WHERE id = $2",
                        amount, target)

    return await lockguard.retry_transaction(conn, body, max_attempts=4, base_delay=0.05,
                                             jitter=0.2)
