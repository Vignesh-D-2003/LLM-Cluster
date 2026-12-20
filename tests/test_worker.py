import os
import subprocess
import sys
import time
from server import store
from server.processes import terminate_tree


def wait_for(predicate, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.1)
    raise AssertionError('Worker did not reach expected state in time.')


def state(identity):
    with store.db() as c:
        return c.execute('SELECT status FROM jobs WHERE id=?', (identity,)).fetchone()[0]


def test_worker_recovers_interrupted_job_and_processes_queue(authorized, project):
    result = authorized.post(f'/api/projects/{project}/documents?name=worker.txt', content=b'Actual background extraction.').json()
    with store.db() as c:
        previous = store.enqueue(c, project, 'train', {})
        c.execute("UPDATE jobs SET status='running' WHERE id=?", (previous,))
    with (store.DATA / 'worker-test.log').open('w') as log:
        worker = subprocess.Popen([sys.executable, '-m', 'server.worker'],
            env={**os.environ, 'STUDIO_DATA': str(store.DATA)},
            stdout=log, stderr=subprocess.STDOUT, start_new_session=os.name != 'nt')
        try:
            wait_for(lambda: state(result['job_id']) == 'succeeded')
            assert state(previous) == 'failed'
            assert authorized.get(f"/api/documents/{result['id']}").json()['text'] == 'Actual background extraction.'
            assert authorized.get('/api/session').json()['worker_online'] is True
        finally:
            terminate_tree(worker)


def test_running_process_cancellation(authorized, project):
    # Loading the ML stack happens in the child; cancel immediately after claim.
    with store.db() as c:
        identity = store.enqueue(c, project, 'generate', {
            'model_id': 'not-loaded', 'prompt': 'hello', 'max_new_tokens': 8})
    with (store.DATA / 'worker-test.log').open('w') as log:
        worker = subprocess.Popen([sys.executable, '-m', 'server.worker'],
            env={**os.environ, 'STUDIO_DATA': str(store.DATA)},
            stdout=log, stderr=subprocess.STDOUT, start_new_session=os.name != 'nt')
        try:
            wait_for(lambda: state(identity) == 'running')
            assert authorized.post(f'/api/jobs/{identity}/cancel').status_code == 200
            wait_for(lambda: state(identity) == 'cancelled')
            assert authorized.get('/api/session').json()['worker_online'] is True
        finally:
            terminate_tree(worker)
