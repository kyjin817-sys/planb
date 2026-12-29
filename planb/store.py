"""장애 이력 저장소. 모든 시각은 UTC epoch 초.

이력은 history/status.json에 쌓고(변경 내역이 git에 남는다), 계산할 때만 메모리 SQLite에 올린다.
"""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HISTORY = ROOT / "history" / "status.json"

SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents(
  service TEXT NOT NULL, incident_id TEXT NOT NULL, name TEXT NOT NULL,
  impact TEXT NOT NULL, status TEXT NOT NULL,
  started INTEGER NOT NULL, ended INTEGER, closed INTEGER,
  url TEXT, components TEXT NOT NULL DEFAULT '[]', flags TEXT NOT NULL DEFAULT '[]',
  PRIMARY KEY(service, incident_id));
CREATE TABLE IF NOT EXISTS coverage(
  service TEXT NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL,
  PRIMARY KEY(service, start));
CREATE TABLE IF NOT EXISTS feed_quality(
  service TEXT PRIMARY KEY, warning TEXT);
"""


def services():
    return json.loads((ROOT / "config" / "services.json").read_text("utf-8"))


def connect(path=":memory:"):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def epoch(text):
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError(f"시간대 없는 시각: {text}")
    return int(dt.astimezone(timezone.utc).timestamp())


def merge_coverage(con, service, start, end):
    """겹치거나 맞닿은 관찰 구간만 합친다. 수집이 끊긴 틈은 그대로 남긴다."""
    rows = con.execute(
        "SELECT start,end FROM coverage WHERE service=? AND start<=? AND end>=?",
        (service, end, start)).fetchall()
    for r in rows:
        start, end = min(start, r["start"]), max(end, r["end"])
        con.execute("DELETE FROM coverage WHERE service=? AND start=?", (service, r["start"]))
    con.execute("INSERT INTO coverage VALUES(?,?,?)", (service, start, end))


TABLES = ("incidents", "coverage", "feed_quality")


def load(path=HISTORY):
    con = connect()
    if Path(path).exists():
        data = json.loads(Path(path).read_text("utf-8"))
        for t in TABLES:
            for row in data[t]:
                con.execute(f"INSERT INTO {t}({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))
    con.commit()
    return con


def dump(con, path=HISTORY):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    parts = []
    for t in TABLES:
        rows = [json.dumps(dict(r), ensure_ascii=False) for r in con.execute(f"SELECT * FROM {t} ORDER BY 1,2")]
        parts.append(f'"{t}": [\n' + ",\n".join(rows) + "\n]")
    tmp = path.with_suffix(".tmp")
    tmp.write_text("{" + ",\n".join(parts) + "}\n", "utf-8")
    tmp.replace(path)
