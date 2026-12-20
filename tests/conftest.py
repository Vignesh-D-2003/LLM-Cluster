import pytest
from fastapi.testclient import TestClient
from server import api, store


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(store, 'DATA', tmp_path)
    monkeypatch.setattr(api, 'PASSWORD', 'test-only-password-12345')
    monkeypatch.setattr(api, 'ORIGIN', 'http://testserver')
    monkeypatch.setattr(api, 'SECURE', False)
    with TestClient(api.app, headers={'Origin': 'http://testserver'}) as client:
        yield client


@pytest.fixture
def authorized(client):
    assert client.post('/api/login', json={'password': 'test-only-password-12345'}).status_code == 200
    return client


@pytest.fixture
def project(authorized):
    return authorized.post('/api/projects', json={'name': 'Test knowledge'}).json()['id']
