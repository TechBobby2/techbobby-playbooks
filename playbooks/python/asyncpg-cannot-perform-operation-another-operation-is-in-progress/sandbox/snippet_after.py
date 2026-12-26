import asyncio
import os

import asyncpg


async def main() -> None:
    pool = await asyncpg.create_pool(os.environ["DATABASE_URL"])
    try:
        results = await asyncio.gather(
            pool.fetchval("SELECT 'first' FROM (SELECT pg_sleep(0.2)) AS s"),
            pool.fetchval("SELECT 'second' FROM (SELECT pg_sleep(0.2)) AS s"),
            return_exceptions=True,
        )
        for item in results:
            print(type(item).__name__, item, sep=": ")
    finally:
        await pool.close()


if __name__ == "__main__":
    asyncio.run(main())
