import datetime
import hashlib
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from typing import List

DB = os.getenv("BORG_DB", "/home/master/papers/papers.sqlite3")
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

CREATE TABLE IF NOT EXISTS blobs(
sum VARCHAR(255) PRIMARY KEY,
data BLOB,
ctime INTEGER NOT NULL,
mtime INTEGER NOT NULL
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


def now():
    return time.time_ns() // 1_000_000


def conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def add(path: str, tagged: bool = False):
    p = os.path.abspath(path)
    s = hash(p)
    """
    1. hash content
    2. store file-name
    3. use PK either on file-name or INT since hashing the file is slow every time
    with open(p, 'rb') as f:
        h1 = hashlib.sha256(f.read()).digest()
    """
    with conn() as c:
        c.execute(
            "INSERT INTO obj(sum,label,mtime) VALUES(?,?,?) ON CONFLICT DO UPDATE SET mtime = excluded.mtime",
            (s, p, now()),
        )
        return row(**dict(c.execute("SELECT * FROM obj WHERE sum=?", (s,)).fetchone()))


def note(path: str):
    add(path)
    head = show(path)
    editor = os.environ.get("EDITOR", "vi")
    with tempfile.NamedTemporaryFile(mode="w+", delete=False) as f:
        if head.strip():
            f.write(head)
        f.flush()
        tmp = f.name
    subprocess.call([editor, tmp])
    with open(tmp, "r") as f:
        content = f.read()
    os.unlink(tmp)
    put(path, content)
    return content


def put(path: str, content: str):
    p = os.path.abspath(path)
    s = hash(p)
    with conn() as c:
        c.execute(
            "INSERT INTO blobs (sum, data, ctime, mtime) VALUES (?, ?,?, ?) ON CONFLICT DO UPDATE SET data = excluded.data, mtime = excluded.mtime;",
            (s, bytes(content, "utf-8"), now(), now()),
        )


def show(path: str):
    p = os.path.abspath(path)
    s = hash(p)
    with conn() as c:
        rows = c.execute(
            """
            SELECT data FROM blobs
            WHERE sum = ?
            ORDER BY ctime ASC
            """,
            (s,),
        ).fetchall()

        parts = []
        for r in rows:
            txt = (r["data"] or b"").decode("utf-8", errors="replace")
            parts.append(txt.rstrip())
        return ("\n\n" + ("-" * 72) + "\n\n").join([p for p in parts if p])


def tag(path: str, pair: List[str]):
    add(path)
    p = os.path.abspath(path)
    s = hash(p)
    key, value = pair if len(pair) == 2 else (pair[0], None)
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
                    GROUP_CONCAT(ot.key || ' ' || COALESCE(ot.value, ''), ',') AS tags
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
                        GROUP_CONCAT(ot.key || ' ' || COALESCE(ot.value, ''), ',') AS tags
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
        s = f"{datetime.datetime.fromtimestamp(path.mtime / 1_000)}  {path.sum[:8]} {path.label}"
        if path.tags:
            s += f" ({path.tags})"
        print(s)


def help():
    exit(
        "borg manages objects\n"
        "borg add <object>\n"
        "borg get <object>\n"
        "borg tag <object> <key> <value?>\n"
        "borg note <object>\n"
        "borg list"
    )


def main():
    cmd = sys.argv[1:2]
    cmds = {"list", "get", "add", "note", "tag"}
    if not cmd or cmd[0] not in cmds:
        help()
    if cmd[0] == "list":
        return pprint(list())
    if not os.path.exists(sys.argv[2]):
        exit("object must be a file")
    if cmd[0] == "get" and len(sys.argv) >= 3:
        return pprint([get(sys.argv[2])])
    if cmd[0] == "add" and len(sys.argv) >= 3:
        return pprint([add(sys.argv[2])])
    if cmd[0] == "note" and len(sys.argv) >= 3:
        return note(sys.argv[2])
    if cmd[0] == "tag" and len(sys.argv) >= 4:
        return pprint([tag(sys.argv[2], sys.argv[3:])])
    help()


if __name__ == "__main__":
    main()
