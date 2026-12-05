"""Durable module records; a write transaction holds its snapshot through validation."""

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3

from app.seed import SEED_ROWS


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.active = ContextVar("workbench_transaction", default=None)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )
            self._reconcile_seed(db)

    @staticmethod
    def _reconcile_seed(db: sqlite3.Connection) -> None:
        """把后加的种子行（按 id）合并进已存在的数据库，保证新场景随代码升级出现。"""
        for name, seed_rows in SEED_ROWS.items():
            row = db.execute(
                "SELECT records FROM modules WHERE name=?", (name,)
            ).fetchone()
            if row is None:
                db.execute(
                    "INSERT INTO modules(name, records) VALUES (?,?)",
                    (name, json.dumps(seed_rows, ensure_ascii=False)),
                )
                continue
            try:
                current = json.loads(row[0])
            except (json.JSONDecodeError, TypeError):
                current = []
            if not isinstance(current, list):
                current = []
            existing_ids = {
                item.get("id") for item in current if isinstance(item, dict)
            }
            added = [item for item in seed_rows if item.get("id") not in existing_ids]
            if added:
                current.extend(added)
                db.execute(
                    "UPDATE modules SET records=? WHERE name=?",
                    (json.dumps(current, ensure_ascii=False), name),
                )

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @contextmanager
    def edit(self, module):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = self.read(db, module)
            token = self.active.set((db, module, records))
            try:
                yield
                db.execute(
                    "INSERT INTO modules(name, records) VALUES (?,?) "
                    "ON CONFLICT(name) DO UPDATE SET records=excluded.records",
                    (module, json.dumps(records, ensure_ascii=False)),
                )
            finally:
                self.active.reset(token)

    @contextmanager
    def edit_modules(self, modules):
        """单个写事务内同时持有多个模块的 JSON 快照，保证跨模块写入原子提交。"""
        if isinstance(modules, str):
            modules = [modules]
        names = list(dict.fromkeys(modules))
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            snapshots = {name: self.read(db, name) for name in names}
            token = self.active.set((db, None, snapshots))
            try:
                yield snapshots
                for name, records in snapshots.items():
                    db.execute(
                        "INSERT INTO modules(name, records) VALUES (?,?) "
                        "ON CONFLICT(name) DO UPDATE SET records=excluded.records",
                        (name, json.dumps(records, ensure_ascii=False)),
                    )
            finally:
                self.active.reset(token)

    @staticmethod
    def read(db, module):
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def module_names(self):
        return sorted(SEED_ROWS)

    def rows(self, module):
        active = self.active.get()
        if active:
            db, current, payload = active
            if current is None and isinstance(payload, dict) and module in payload:
                return payload[module]
            return payload if module == current else self.read(db, module)
        with closing(self.connect()) as db:
            return self.read(db, module)

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    def overview(self):
        with closing(self.connect()) as db:
            modules = []
            for key, encoded in db.execute(
                "SELECT name, records FROM modules ORDER BY name"
            ):
                rows = json.loads(encoded)
                modules.append(
                    dict(
                        name=key,
                        created=len(rows),
                        pending=sum(bool(r.get("pending")) for r in rows),
                        abnormal=sum(bool(r.get("abnormal")) for r in rows),
                    )
                )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}


store = Store()
