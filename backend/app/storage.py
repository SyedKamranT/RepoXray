import json
import os

import aiosqlite

from .exporters import summary


class Store:
    def __init__(self, folder):
        self.folder = folder
        self.snapshots = {}

    async def init(self):
        self.folder.mkdir(exist_ok=True, parents=True)
        for path in sorted((self.folder / "snapshots").glob("*.json")):
            run = json.loads(path.read_text(encoding="utf-8"))
            self.snapshots[run["run_id"]] = run
        self.db = await aiosqlite.connect(
            os.getenv("REPOXRAY_DB", self.folder / "runs.sqlite"), isolation_level=None
        )
        await self.db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, owner TEXT, info TEXT, data TEXT);
        CREATE TABLE IF NOT EXISTS ci_rules(run TEXT, finding TEXT, data TEXT NOT NULL,
        PRIMARY KEY(run,finding));
        CREATE TABLE IF NOT EXISTS branches(owner TEXT, run TEXT, finding TEXT, id TEXT, parent TEXT, data TEXT,
        PRIMARY KEY(owner,run,finding,id));
        """)
        async with self.db.execute(
            "SELECT owner,data FROM runs WHERE json_extract(info,'$.status')='running'"
        ) as cursor:
            for owner, data in await cursor.fetchall():
                await self.save(
                    owner,
                    {
                        **json.loads(data),
                        "status": "error",
                        "error": "Server restarted. Start a new audit.",
                    },
                )

    async def save(self, owner, r):
        await self.db.execute(
            "INSERT OR REPLACE INTO runs VALUES (?,?,?,?)",
            (r["run_id"], owner, json.dumps(summary(r)), json.dumps(r)),
        )

    async def list(self, owner):
        async with self.db.execute(
            "SELECT info FROM runs WHERE owner=? ORDER BY rowid DESC LIMIT 100", (owner,)
        ) as cursor:
            return [json.loads(x[0]) for x in await cursor.fetchall()]

    async def rules(self, run):
        if run["run_id"] in self.snapshots:
            return run.get("semgrep_rules", {})
        async with self.db.execute(
            "SELECT finding,data FROM ci_rules WHERE run=?", (run["run_id"],)
        ) as cursor:
            return {fid: json.loads(data) for fid, data in await cursor.fetchall()}

    async def add_rule(self, rid, fid, rule):
        await self.db.execute(
            "INSERT OR IGNORE INTO ci_rules VALUES (?,?,?)", (rid, fid, json.dumps(rule))
        )

    async def get(self, owner, rid):
        if rid in self.snapshots:
            return self.snapshots[rid]
        async with self.db.execute(
            "SELECT data FROM runs WHERE id=? AND owner=?", (rid, owner)
        ) as cursor:
            row = await cursor.fetchone()
            return json.loads(row[0]) if row else None

    async def turns(self, owner, rid, fid):
        async with self.db.execute(
            "SELECT data FROM branches WHERE owner=? AND run=? AND finding=? ORDER BY rowid",
            (owner, rid, fid),
        ) as cursor:
            return [json.loads(row[0]) for row in await cursor.fetchall()]

    async def add_turn(self, owner, rid, fid, data):
        await self.db.execute(
            "INSERT INTO branches VALUES(?,?,?,?,?,?)",
            (owner, rid, fid, data["response_id"], data["parent_response_id"], json.dumps(data)),
        )
