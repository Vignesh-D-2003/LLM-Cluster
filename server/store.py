import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

DATA = Path(os.environ.get('STUDIO_DATA', './data')).resolve()


@contextmanager
def db():
    DATA.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATA / 'studio.db', timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys=ON')
    try:
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    finally:
        connection.close()


def init():
    with db() as c:
        if c.execute('PRAGMA user_version').fetchone()[0] > 1:
            raise RuntimeError('Database schema is newer than this application. Restore the matching application version.')
        c.execute('PRAGMA journal_mode=WAL')
        c.executescript('''
        CREATE TABLE IF NOT EXISTS projects (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS documents (
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
            name TEXT NOT NULL, text TEXT NOT NULL DEFAULT '', state TEXT NOT NULL,
            error TEXT, revision INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id),
            kind TEXT NOT NULL, status TEXT NOT NULL, config TEXT NOT NULL,
            progress REAL NOT NULL DEFAULT 0, message TEXT NOT NULL DEFAULT '',
            result TEXT, error TEXT, cancel INTEGER NOT NULL DEFAULT 0,
            created REAL NOT NULL, updated REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS jobs_queue ON jobs(status, created);
        CREATE TABLE IF NOT EXISTS metrics (
            job_id TEXT REFERENCES jobs(id), step INTEGER, loss REAL,
            PRIMARY KEY(job_id, step));
        CREATE TABLE IF NOT EXISTS sessions (token TEXT PRIMARY KEY, expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS login_attempts (ip TEXT, created REAL);
        CREATE TABLE IF NOT EXISTS worker (id INTEGER PRIMARY KEY, heartbeat REAL NOT NULL);
        PRAGMA user_version=1;
        ''')


def enqueue(c, project_id, kind, config):
    if c.execute("SELECT count(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0] >= 20:
        raise ValueError('Queue is full. Wait for jobs to finish.')
    identity = uuid4().hex
    now = time.time()
    c.execute('INSERT INTO jobs(id,project_id,kind,status,config,created,updated) VALUES(?,?,?,?,?,?,?)',
              (identity, project_id, kind, 'queued', json.dumps(config), now, now))
    return identity


def public_job(row):
    value = dict(row)
    value.pop('config', None)
    value['result'] = json.loads(value['result']) if value['result'] else None
    return value
