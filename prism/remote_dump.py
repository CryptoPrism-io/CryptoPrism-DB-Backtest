"""Runs INSIDE the onchain container (piped over ssh). Read-only: one SELECT, rows to stdout as CSV.

usage: python - <database> -b64 <base64-encoded SQL>   (stdin carries this script)
       python - <database> <sql-file-in-container>
"""
import asyncio
import base64
import csv
import os
import sys

sys.path.insert(0, os.getcwd())
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from src.core import database  # noqa: E402

FORBIDDEN = ("insert", "update", "delete", "create", "drop", "alter", "truncate", "grant")


def _sql_from_args(argv: list[str]) -> str:
    if len(argv) >= 3 and argv[1] == "-b64":
        return base64.b64decode(argv[2]).decode()
    return open(argv[1]).read()


async def main(argv: list[str]) -> None:
    db = argv[0]
    sql = _sql_from_args(argv)
    low = " " + sql.lower() + " "
    if not low.strip().startswith("select") or any(f" {w} " in low for w in FORBIDDEN):
        raise SystemExit("refused: only a plain SELECT is allowed")
    engine = database.engine
    if db != "dbcp":
        engine = create_async_engine(database.engine.url.set(database=db), connect_args=database._db_connect_args)
    out = csv.writer(sys.stdout)
    async with engine.connect() as conn:
        await conn.execute(text("set transaction read only"))
        # Buffered fetch (one round trip): a streamed server-side cursor was ~50x slower here.
        res = await conn.execute(text(sql))
        out.writerow(list(res.keys()))
        out.writerows(res)
    await engine.dispose()


asyncio.run(main(sys.argv[1:]))
