"""SQLite-backed task history and evidence. No synthetic production data."""
import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

def now():
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

def dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))

class Store:
    def __init__(self, directory):
        self.root = Path(directory).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = self.root / "autotest.sqlite3"
        with self.connect() as c:
            c.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, created TEXT, data TEXT);
            CREATE TABLE IF NOT EXISTS events(run_id TEXT, seq INTEGER, data TEXT, PRIMARY KEY(run_id,seq));
            CREATE TABLE IF NOT EXISTS samples(run_id TEXT, seq INTEGER, data TEXT, PRIMARY KEY(run_id,seq));
            CREATE TABLE IF NOT EXISTS issues(run_id TEXT, signature TEXT, data TEXT, PRIMARY KEY(run_id,signature));
            """)
            for row in c.execute("SELECT id,data FROM runs"):
                data=json.loads(row[1])
                if data["status"] in ("starting","running","paused","stopping"):
                    data.update(status="interrupted", message="平台上次退出，测试未正常结束。", ended=now())
                    c.execute("UPDATE runs SET data=? WHERE id=?", (dump(data),row[0]))

    def connect(self):
        return sqlite3.connect(self.db, timeout=10)

    def save_run(self, run):
        with self.connect() as c:
            c.execute("INSERT INTO runs VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                      (run["id"],run["created"],dump(run)))

    def get(self, runid):
        with self.connect() as c:
            row=c.execute("SELECT data FROM runs WHERE id=?", (runid,)).fetchone()
        return json.loads(row[0]) if row else None

    def list_runs(self):
        with self.connect() as c:
            return [json.loads(r[0]) for r in c.execute("SELECT data FROM runs ORDER BY created DESC, rowid DESC LIMIT 100")]

    def add_event(self, runid, event):
        with self.connect() as c:
            c.execute("INSERT INTO events VALUES(?,?,?)",(runid,event["seq"],dump(event)))

    def add_sample(self, runid, sample):
        with self.connect() as c:
            c.execute("INSERT INTO samples VALUES(?,?,?)",(runid,sample["seq"],dump(sample)))

    def events(self, runid, limit=0):
        with self.connect() as c:
            sql="SELECT data FROM events WHERE run_id=? ORDER BY seq DESC"
            params=[runid]
            if limit: sql+=" LIMIT ?"; params.append(limit)
            return [json.loads(r[0]) for r in c.execute(sql,params)]

    def samples(self, runid, limit=0):
        with self.connect() as c:
            sql="SELECT data FROM samples WHERE run_id=? ORDER BY seq DESC"
            params=[runid]
            if limit: sql+=" LIMIT ?"; params.append(limit)
            return list(reversed([json.loads(r[0]) for r in c.execute(sql,params)]))

    def issues(self, runid):
        with self.connect() as c:
            return [json.loads(r[0]) for r in c.execute("SELECT data FROM issues WHERE run_id=? ORDER BY rowid",(runid,))]

    def add_issue(self, runid, signature, issue):
        with self.connect() as c:
            row=c.execute("SELECT data FROM issues WHERE run_id=? AND signature=?",(runid,signature)).fetchone()
            if row:
                saved=json.loads(row[0])
                saved["count"]+=1
                saved["occurrences"].append({"time":issue["time"],"event_seq":issue["event_seq"],"round":issue["round"],"before":issue.get("before"),"after":issue.get("after")})
                c.execute("UPDATE issues SET data=? WHERE run_id=? AND signature=?",(dump(saved),runid,signature))
                return saved
            issue["id"]="BUG-%03d" % (c.execute("SELECT count(*) FROM issues WHERE run_id=?",(runid,)).fetchone()[0]+1)
            issue["count"]=1
            issue["occurrences"]=[{"time":issue["time"],"event_seq":issue["event_seq"],"round":issue["round"],"before":issue.get("before"),"after":issue.get("after")}]
            c.execute("INSERT INTO issues VALUES(?,?,?)",(runid,signature,dump(issue)))
            return issue

    def evidence_dir(self, runid):
        path=self.root/"evidence"/runid
        path.mkdir(parents=True,exist_ok=True)
        return path
