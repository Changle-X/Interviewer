"""单机演示的跨会话请求上限。只保存预占时间，不保存用户信息。"""

import os
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

DEADLINE = datetime.fromisoformat("2026-12-28T00:00:00+08:00").timestamp()
TOTAL = 120
PER_MINUTE = 12
PUBLIC = os.environ.get("INTERVIEWER_PUBLIC_DEMO") == "1"
DATABASE = Path(__file__).resolve().parent / "private" / "demo.sqlite"


def online_open() -> bool:
    return not PUBLIC or time.time() < DEADLINE


def check_capacity(needed: int) -> str:
    """检查剩余总次数和当前限频，不扣次数。结果不保证后续一定可用。"""
    return _capacity(needed, consume=False)


def reserve(needed: int = 1) -> str:
    """剩余总次数至少为 needed 时只预占本次请求，失败或超时不返还。"""
    return _capacity(needed, consume=True)


def _capacity(needed: int, *, consume: bool) -> str:
    if not PUBLIC:
        return ""
    if not isinstance(needed, int) or needed < 1:
        raise ValueError("所需请求次数必须为正整数。")
    try:
        DATABASE.parent.mkdir(exist_ok=True)
        with closing(sqlite3.connect(DATABASE, timeout=2)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = time.time()
            if now >= DEADLINE:
                return "演示的联网时段已结束。"
            db.execute("CREATE TABLE IF NOT EXISTS attempts (ts REAL NOT NULL)")
            total, recent = db.execute(
                "SELECT count(*), count(CASE WHEN ts > ? THEN 1 END) FROM attempts",
                (now - 60,),
            ).fetchone()
            if total >= TOTAL:
                return "演示的共享联网额度已用完。"
            if TOTAL - total < needed:
                return f"演示的共享联网额度不足，还需要 {needed} 次请求。"
            if recent >= PER_MINUTE:
                return "当前使用人数较多，请稍后再试。"
            if consume:
                db.execute("INSERT INTO attempts VALUES (?)", (now,))
        return ""
    except (OSError, sqlite3.Error):
        return "暂时无法核对联网额度。"
