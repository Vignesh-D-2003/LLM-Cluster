import json
import time
from server import store
from server.task import execute
from server.worker import fail_job


def extract(authorized, project, text=b'This is the training dataset.'):
    response = authorized.post(f'/api/projects/{project}/documents?name=notes.txt', content=text)
    assert response.status_code == 202
    data = response.json()
    with store.db() as c:
        c.execute("UPDATE jobs SET status='running' WHERE id=?", (data['job_id'],))
    execute(data['job_id'])
    return data


def test_auth_origin_logout_and_headers(client):
    assert client.get('/api/projects').status_code == 401
    assert client.post('/api/login', json={'password': 'wrong'}, headers={'Origin': 'https://foreign.invalid'}).status_code == 403
    assert client.post('/api/login', json={'password': 'wrong'}).status_code == 401
    response = client.post('/api/login', json={'password': 'test-only-password-12345'})
    assert response.status_code == 200
    cookie = response.headers['set-cookie'].lower()
    assert 'httponly' in cookie and 'samesite=strict' in cookie
    assert client.get('/api/session').status_code == 200
    assert response.headers['cache-control'] == 'no-store'
    assert 'frame-ancestors' in response.headers['content-security-policy']
    assert client.post('/api/logout').status_code == 200
    assert client.get('/api/session').status_code == 401


def test_login_rate_limit(client):
    for _ in range(10):
        assert client.post('/api/login', json={'password': 'wrong'}).status_code == 401
    assert client.post('/api/login', json={'password': 'test-only-password-12345'}).status_code == 429


def test_expired_session_is_rejected(authorized):
    with store.db() as c:
        c.execute('UPDATE sessions SET expires=?', (time.time() - 1,))
    assert authorized.get('/api/projects').status_code == 401


def test_document_lifecycle_and_immutable_training_snapshot(authorized, project):
    data = extract(authorized, project)
    doc = authorized.get(f"/api/documents/{data['id']}").json()
    assert doc['state'] == 'ready' and doc['text'] == 'This is the training dataset.'
    train = authorized.post(f'/api/projects/{project}/train', json={'base_model': 'HuggingFaceTB/SmolLM2-135M'})
    assert train.status_code == 202
    edited = {'text': 'Updated dataset.', 'revision': doc['revision']}
    assert authorized.put(f"/api/documents/{doc['id']}", json=edited).status_code == 200
    assert authorized.put(f"/api/documents/{doc['id']}", json=edited).status_code == 409
    with store.db() as c:
        config = json.loads(c.execute('SELECT config FROM jobs WHERE id=?', (train.json()['id'],)).fetchone()[0])
    assert config['documents'][0]['text'] == 'This is the training dataset.'
    assert authorized.delete(f"/api/documents/{doc['id']}").status_code == 200
    assert authorized.get(f"/api/documents/{doc['id']}").status_code == 404
    assert not (store.DATA / 'uploads' / doc['id']).exists()


def test_upload_validation_and_atomic_queue_limit(authorized, project):
    base = f'/api/projects/{project}/documents'
    assert authorized.post(base + '?name=../secret.txt', content=b'x').status_code == 400
    assert authorized.post(base + '?name=program.exe', content=b'x').status_code == 400
    assert authorized.post(base + '?name=empty.txt', content=b'').status_code == 400
    assert authorized.post(base + '?name=large.txt', content=b'x', headers={'Content-Length': str(21 * 1024 * 1024)}).status_code == 413
    with store.db() as c:
        for _ in range(20):
            store.enqueue(c, project, 'generate', {})
    assert authorized.post(base + '?name=queue.txt', content=b'x').status_code == 429
    assert authorized.get(f'/api/projects/{project}/documents').json() == []
    assert list((store.DATA / 'uploads').iterdir()) == []


def test_training_validation(authorized, project):
    url = f'/api/projects/{project}/train'
    assert authorized.post(url, json={'base_model': 'HuggingFaceTB/SmolLM2-135M'}).status_code == 400
    assert authorized.post(url, json={'base_model': '/arbitrary/local/path'}).status_code == 400
    assert authorized.post(url, json={'base_model': 'HuggingFaceTB/SmolLM2-135M', 'epochs': 0}).status_code == 422


def test_queued_cancel_releases_document(authorized, project):
    result = authorized.post(f'/api/projects/{project}/documents?name=notes.txt', content=b'Hello').json()
    assert authorized.delete(f"/api/documents/{result['id']}").status_code == 409
    assert authorized.post(f"/api/jobs/{result['job_id']}/cancel").status_code == 200
    assert authorized.get(f"/api/documents/{result['id']}").json()['state'] == 'failed'
    assert authorized.post(f"/api/jobs/{result['job_id']}/cancel").status_code == 409
    assert authorized.delete(f"/api/documents/{result['id']}").status_code == 200


def test_running_cancel_cannot_publish_result(authorized, project):
    result = authorized.post(f'/api/projects/{project}/documents?name=notes.txt', content=b'Hello').json()
    with store.db() as c:
        c.execute("UPDATE jobs SET status='running' WHERE id=?", (result['job_id'],))
    authorized.post(f"/api/jobs/{result['job_id']}/cancel")
    execute(result['job_id'])
    fail_job(result['job_id'], 'cancelled', 'Cancelled')
    jobs = authorized.get(f'/api/projects/{project}/jobs').json()
    assert jobs[0]['status'] == 'cancelled' and jobs[0]['result'] is None


def test_worker_failure_is_visible(authorized, project):
    result = authorized.post(f'/api/projects/{project}/documents?name=notes.txt', content=b'Hello').json()
    with store.db() as c:
        c.execute("UPDATE jobs SET status='running' WHERE id=?", (result['job_id'],))
    fail_job(result['job_id'], 'failed', 'Interrupted')
    assert authorized.get(f"/api/documents/{result['id']}").json()['error'] == 'Interrupted'


def test_exports_remain_visible_beyond_job_history(authorized, project):
    with store.db() as c:
        model = store.enqueue(c, project, 'train', {})
        c.execute("UPDATE jobs SET status='succeeded',result='{}' WHERE id=?", (model,))
        for _ in range(110):
            job = store.enqueue(c, project, 'generate', {})
            c.execute("UPDATE jobs SET status='succeeded' WHERE id=?", (job,))
    assert len(authorized.get(f'/api/projects/{project}/jobs').json()) == 100
    assert authorized.get(f'/api/projects/{project}/models').json()[0]['id'] == model


def test_download_requires_completed_model(authorized, project):
    assert authorized.get('/api/models/does-not-exist/download').status_code == 404
    with store.db() as c:
        model = store.enqueue(c, project, 'train', {})
    assert authorized.get(f'/api/models/{model}/download').status_code == 404


def test_metrics_are_bounded_and_keep_endpoints(authorized, project):
    with store.db() as c:
        job = store.enqueue(c, project, 'train', {})
        c.executemany('INSERT INTO metrics VALUES(?,?,?)', [(job, step, 1.0) for step in range(1, 10001)])
    points = authorized.get(f'/api/jobs/{job}/metrics').json()
    assert len(points) <= 1002
    assert points[0]['step'] == 1 and points[-1]['step'] == 10000
