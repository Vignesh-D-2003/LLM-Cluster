"""Single-host durable queue; one child process at a time owns compute resources."""
import json
import logging
import os
import signal
import subprocess
import sys
import time

from filelock import FileLock
from server import store

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
stopping = False


def stop(*_):
    global stopping
    stopping = True


def fail_job(identity, status, message):
    with store.db() as c:
        row = c.execute('SELECT kind,config FROM jobs WHERE id=?', (identity,)).fetchone()
        c.execute("UPDATE jobs SET status=?,error=?,updated=? WHERE id=? AND status='running'",
                  (status, message, time.time(), identity))
        if row and row['kind'] == 'extract':
            c.execute("UPDATE documents SET state='failed',error=? WHERE id=? AND state='processing'",
                      (message, json.loads(row['config'])['document_id']))


def terminate(child):
    if child.poll() is not None:
        return
    if os.name != 'nt':
        os.killpg(child.pid, signal.SIGTERM)
    else:
        child.terminate()
    try:
        child.wait(timeout=10)
    except subprocess.TimeoutExpired:
        if os.name != 'nt':
            os.killpg(child.pid, signal.SIGKILL)
        else:
            child.kill()
        child.wait()


def main():
    store.init()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    # Prevent two worker supervisors from recovering each other's active jobs.
    with FileLock(str(store.DATA / 'worker.lock'), timeout=0):
        with store.db() as c:
            interrupted = [row[0] for row in c.execute("SELECT id FROM jobs WHERE status='running'")]
        for identity in interrupted:
            fail_job(identity, 'failed', 'Worker was interrupted. Start a new job to retry.')
        logs = store.DATA / 'logs'
        logs.mkdir(exist_ok=True)
        while not stopping:
            with store.db() as c:
                c.execute('BEGIN IMMEDIATE')
                c.execute('INSERT OR REPLACE INTO worker VALUES(1,?)', (time.time(),))
                row = c.execute("SELECT * FROM jobs WHERE status='queued' ORDER BY created LIMIT 1").fetchone()
                if row:
                    c.execute("UPDATE jobs SET status='running',updated=? WHERE id=?", (time.time(), row['id']))
            if not row:
                time.sleep(1)
                continue
            identity = row['id']
            timeout = {'extract': 300, 'generate': 600, 'train': 86400}[row['kind']]
            logging.info('Starting %s job %s', row['kind'], identity)
            started = time.monotonic()
            with (logs / f'{identity}.log').open('w', encoding='utf-8') as log:
                child = subprocess.Popen([sys.executable, '-m', 'server.task', identity],
                    stdout=log, stderr=subprocess.STDOUT, start_new_session=os.name != 'nt')
                try:
                    while child.poll() is None:
                        with store.db() as c:
                            c.execute('INSERT OR REPLACE INTO worker VALUES(1,?)', (time.time(),))
                            cancelled = c.execute('SELECT cancel FROM jobs WHERE id=?', (identity,)).fetchone()[0]
                        timed_out = time.monotonic() - started > timeout
                        if stopping or cancelled or timed_out:
                            terminate(child)
                            fail_job(identity, 'cancelled' if cancelled else 'failed',
                                'Cancelled by operator.' if cancelled else 'Worker stopped or job exceeded its time limit.')
                            break
                        time.sleep(1)
                finally:
                    terminate(child)
            with store.db() as c:
                state = c.execute('SELECT status FROM jobs WHERE id=?', (identity,)).fetchone()[0]
            if state == 'running':
                fail_job(identity, 'failed', 'Job process exited unexpectedly. Check the server job log.')
        with store.db() as c:
            c.execute('DELETE FROM worker WHERE id=1')


if __name__ == '__main__':
    main()
