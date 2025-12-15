import datetime
import hashlib
import os
import sqlite3
import sys
import time
from dataclasses import dataclass
from typing import List

DB = "/home/master/papers/papers.sqlite3"
SCHEMA = """CREATE TABLE IF NOT EXISTS obj(
sum VARCHAR(255) PRIMARY KEY,
label TEXT NOT NULL,
mtime INTEGER
);

CREATE TABLE IF NOT EXISTS tags (
sum VARCHAR(255),
key VARCHAR(255),
value TEXT,
PRIMARY KEY (sum,key)
);

CREATE INDEX IF NOT EXISTS label_idx ON obj(label);
CREATE UNIQUE INDEX IF NOT EXISTS tag_idx ON tags(sum,key);
"""


@dataclass
class row:
    sum: str
    label: str
    mtime: int
    tags: str | None = None


@dataclass
class pair:
    key: str
    value: str | None


def hash(p: str):
    return hashlib.sha256(p.encode()).hexdigest()


def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def add(path: str, tagged: bool = False):
    p = os.path.abspath(path)
    now = time.time_ns() // 1_000_000
    s = hash(p)
    with conn() as c:
        c.execute(
            "INSERT INTO obj(sum,label,mtime) VALUES(?,?,?) ON CONFLICT DO UPDATE SET mtime = excluded.mtime",
            (s, p, now),
        )
        return row(**dict(c.execute("SELECT * FROM obj WHERE sum=?", (s,)).fetchone()))


def tag(path: str, pair: List[str]):
    add(path)
    p = os.path.abspath(path)
    s = hash(p)
    key, value = tuple(pair)
    with conn() as c:
        c.execute(
            "INSERT INTO tags (sum, key,value) VALUES (?, ?, ?) ON CONFLICT DO UPDATE SET value = excluded.value;",
            (s, key, value),
        )
    return get(path)


def list():
    with conn() as c:
        return [
            row(**dict(r))
            for r in c.execute(
                """
                SELECT
                    o.*,
                    GROUP_CONCAT(ot.key || '=' || COALESCE(ot.value, ''), ', ') AS tags
                FROM obj o
                LEFT JOIN tags ot ON o.sum = ot.sum
                GROUP BY o.sum
                ORDER BY o.mtime DESC
                """
            )
        ]


def get(path: str):
    p = os.path.abspath(path)
    s = hash(p)
    with conn() as c:
        return row(
            **dict(
                c.execute(
                    """
                    SELECT
                        o.*,
                        GROUP_CONCAT(ot.key || '=' || COALESCE(ot.value, ''), ', ') AS tags
                    FROM obj o
                    LEFT JOIN tags ot ON o.sum = ot.sum
                    WHERE o.sum = ?
                    GROUP BY o.sum;
                    """,
                    (s,),
                ).fetchone()
            )
        )


def pprint(paths: List[row]):
    for path in paths:
        s = f"{datetime.datetime.fromtimestamp(path.mtime / 1_000)}  {path.sum[:8]} {os.path.relpath(path.label)}"
        if path.tags:
            s += f" ({path.tags})"
        print(s)


def main():
    cmd = sys.argv[1:2]
    if not cmd:
        return print(
            "borg manages papers\nborg add <paper>\nborg get <paper>\nborg tag <paper> <key> <value?>\nborg list"
        )
    if cmd[0] == "list":
        return pprint(list())
    if not os.path.isfile(sys.argv[2]) or os.path.splitext(sys.argv[2])[1] != ".pdf":
        exit("not a supported file")
    if cmd[0] == "get" and len(sys.argv) >= 3:
        return pprint([get(sys.argv[2])])
    if cmd[0] == "add" and len(sys.argv) >= 3:
        return pprint([add(sys.argv[2])])
    if cmd[0] == "tag" and len(sys.argv) >= 4:
        return pprint([tag(sys.argv[2], sys.argv[3:])])
    print("borg manages papers\n --add <paper>\n --list")


if __name__ == "__main__":
    main()
