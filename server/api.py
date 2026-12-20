import hashlib
import json
import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from server import store

PASSWORD = os.environ.get('STUDIO_PASSWORD', '')
ORIGIN = os.environ.get('STUDIO_ORIGIN', 'http://localhost:8080').rstrip('/')
SECURE = os.environ.get('STUDIO_SECURE_COOKIE', 'false').lower() == 'true'
MAX_UPLOAD = 20 * 1024 * 1024
MAX_TEXT = 2_000_000
ALLOWED = {'.txt', '.md', '.csv', '.pdf', '.docx', '.png', '.jpg', '.jpeg', '.webp', '.tiff'}
MODELS = set(os.environ.get('STUDIO_MODELS', 'HuggingFaceTB/SmolLM2-135M,HuggingFaceTB/SmolLM2-360M').split(','))


@asynccontextmanager
async def lifespan(app):
    if len(PASSWORD) < 16:
        raise RuntimeError('STUDIO_PASSWORD must contain at least 16 characters.')
    store.init()
    yield


app = FastAPI(title='Local Model Studio API', version='1.0.0', lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware('http')
async def security(request: Request, call_next):
    if request.method not in {'GET', 'HEAD', 'OPTIONS'}:
        if request.headers.get('origin') != ORIGIN:
            return Response('Origin rejected', status_code=403)
        try:
            length = int(request.headers.get('content-length', '0') or '0')
        except ValueError:
            return Response('Invalid content length', status_code=400)
        if length < 0:
            return Response('Invalid content length', status_code=400)
        if length > MAX_UPLOAD:
            return Response('Request too large', status_code=413)
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'same-origin'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    if request.url.path.startswith('/api'):
        response.headers['Cache-Control'] = 'no-store'
    return response


def token_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def authenticated(request: Request):
    token = request.cookies.get('studio_session', '')
    with store.db() as c:
        session = c.execute('SELECT expires FROM sessions WHERE token=?', (token_hash(token),)).fetchone()
    if not session or session['expires'] < time.time():
        raise HTTPException(401, 'Please sign in.')


class Login(BaseModel):
    password: str = Field(max_length=512)


@app.post('/api/login')
def login(body: Login, request: Request, response: Response):
    ip = request.client.host if request.client else 'unknown'
    now = time.time()
    with store.db() as c:
        c.execute('BEGIN IMMEDIATE')
        c.execute('DELETE FROM login_attempts WHERE created < ?', (now - 300,))
        count = c.execute('SELECT count(*) FROM login_attempts WHERE ip=?', (ip,)).fetchone()[0]
        if count >= 10:
            raise HTTPException(429, 'Too many attempts. Try again in five minutes.')
        c.execute('INSERT INTO login_attempts VALUES(?,?)', (ip, now))
    if not secrets.compare_digest(body.password.encode(), PASSWORD.encode()):
        raise HTTPException(401, 'Incorrect password.')
    token = secrets.token_urlsafe(32)
    with store.db() as c:
        c.execute('DELETE FROM sessions WHERE expires < ?', (now,))
        c.execute('INSERT INTO sessions VALUES(?,?)', (token_hash(token), now + 43200))
    response.set_cookie('studio_session', token, httponly=True, secure=SECURE,
                        samesite='strict', max_age=43200, path='/')
    return {'ok': True}


@app.post('/api/logout', dependencies=[Depends(authenticated)])
def logout(request: Request, response: Response):
    with store.db() as c:
        c.execute('DELETE FROM sessions WHERE token=?', (token_hash(request.cookies.get('studio_session', '')),))
    response.delete_cookie('studio_session', path='/')
    return {'ok': True}


@app.get('/api/health')
def health():
    with store.db() as c:
        c.execute('SELECT 1')
    return {'status': 'ok'}


@app.get('/api/session', dependencies=[Depends(authenticated)])
def session():
    with store.db() as c:
        row = c.execute('SELECT heartbeat FROM worker WHERE id=1').fetchone()
    return {'models': sorted(MODELS), 'worker_online': bool(row and time.time() - row[0] < 15)}


class Project(BaseModel):
    name: str = Field(min_length=1, max_length=80, pattern=r'.*\S.*')


def project_exists(c, identity):
    if not c.execute('SELECT id FROM projects WHERE id=?', (identity,)).fetchone():
        raise HTTPException(404, 'Project not found.')


@app.get('/api/projects', dependencies=[Depends(authenticated)])
def projects():
    with store.db() as c:
        return [dict(row) for row in c.execute('SELECT * FROM projects ORDER BY created DESC')]


@app.post('/api/projects', status_code=201, dependencies=[Depends(authenticated)])
def create_project(body: Project):
    identity = uuid4().hex
    with store.db() as c:
        c.execute('INSERT INTO projects VALUES(?,?,?)', (identity, body.name.strip(), time.time()))
    return {'id': identity}


@app.get('/api/projects/{identity}/documents', dependencies=[Depends(authenticated)])
def documents(identity: str):
    with store.db() as c:
        project_exists(c, identity)
        return [dict(row) for row in c.execute('SELECT id,name,state,error,revision,created,length(text) AS characters FROM documents WHERE project_id=? ORDER BY created DESC', (identity,))]


@app.post('/api/projects/{identity}/documents', status_code=202, dependencies=[Depends(authenticated)])
async def upload(identity: str, request: Request, name: str):
    if len(name) > 200 or '/' in name or '\\' in name or Path(name).suffix.lower() not in ALLOWED:
        raise HTTPException(400, 'Unsupported filename or format.')
    with store.db() as c:
        project_exists(c, identity)
    doc_id = uuid4().hex
    directory = store.DATA / 'uploads'
    directory.mkdir(exist_ok=True)
    path = directory / doc_id
    size = 0
    try:
        with path.open('xb') as file:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise HTTPException(413, 'Maximum upload size is 20 MB.')
                file.write(chunk)
        if not size:
            raise HTTPException(400, 'File is empty.')
        with store.db() as c:
            c.execute('BEGIN IMMEDIATE')
            c.execute('INSERT INTO documents(id,project_id,name,state,created) VALUES(?,?,?,?,?)',
                      (doc_id, identity, name, 'processing', time.time()))
            job_id = store.enqueue(c, identity, 'extract', {'document_id': doc_id, 'name': name})
        return {'id': doc_id, 'job_id': job_id}
    except ValueError as exc:
        path.unlink(missing_ok=True)
        raise HTTPException(429, str(exc)) from exc
    except BaseException:
        path.unlink(missing_ok=True)
        raise


@app.get('/api/documents/{identity}', dependencies=[Depends(authenticated)])
def document(identity: str):
    with store.db() as c:
        row = c.execute('SELECT * FROM documents WHERE id=?', (identity,)).fetchone()
    if not row:
        raise HTTPException(404, 'Document not found.')
    return dict(row)


class Edit(BaseModel):
    text: str = Field(max_length=MAX_TEXT)
    revision: int = Field(ge=0)


@app.put('/api/documents/{identity}', dependencies=[Depends(authenticated)])
def edit(identity: str, body: Edit):
    with store.db() as c:
        count = c.execute("UPDATE documents SET text=?,revision=revision+1,state='ready',error=NULL WHERE id=? AND revision=? AND state!='processing'",
                          (body.text, identity, body.revision)).rowcount
        if not count:
            raise HTTPException(409, 'Document changed or is processing. Reopen it before editing.')
    return {'revision': body.revision + 1}


@app.delete('/api/documents/{identity}', dependencies=[Depends(authenticated)])
def delete_document(identity: str):
    with store.db() as c:
        row = c.execute('SELECT state FROM documents WHERE id=?', (identity,)).fetchone()
        if not row:
            raise HTTPException(404, 'Document not found.')
        if row[0] == 'processing':
            raise HTTPException(409, 'Wait for extraction to finish or cancel its job.')
        c.execute('DELETE FROM documents WHERE id=?', (identity,))
    (store.DATA / 'uploads' / identity).unlink(missing_ok=True)
    return {'ok': True}


class Train(BaseModel):
    base_model: str
    epochs: int = Field(default=1, ge=1, le=10)
    learning_rate: float = Field(default=0.0002, ge=0.000001, le=0.01)
    block_size: int = Field(default=256, ge=32, le=512)
    offline: bool = False


@app.post('/api/projects/{identity}/train', status_code=202, dependencies=[Depends(authenticated)])
def start_train(identity: str, body: Train):
    if body.base_model not in MODELS:
        raise HTTPException(400, 'Select a configured base model.')
    with store.db() as c:
        c.execute('BEGIN IMMEDIATE')
        project_exists(c, identity)
        rows = c.execute("SELECT id,text,revision FROM documents WHERE project_id=? AND state='ready' AND length(trim(text))>0", (identity,)).fetchall()
        if not rows:
            raise HTTPException(400, 'Add at least one document with extracted text.')
        if sum(len(row['text']) for row in rows) > MAX_TEXT:
            raise HTTPException(400, 'Dataset exceeds the 2 million character limit.')
        config = body.model_dump()
        config['documents'] = [dict(row) for row in rows]
        try:
            job = store.enqueue(c, identity, 'train', config)
        except ValueError as exc:
            raise HTTPException(429, str(exc)) from exc
    return {'id': job}


@app.get('/api/projects/{identity}/jobs', dependencies=[Depends(authenticated)])
def jobs(identity: str):
    with store.db() as c:
        project_exists(c, identity)
        return [store.public_job(row) for row in c.execute('SELECT * FROM jobs WHERE project_id=? ORDER BY created DESC LIMIT 100', (identity,))]


@app.get('/api/projects/{identity}/models', dependencies=[Depends(authenticated)])
def models(identity: str):
    with store.db() as c:
        project_exists(c, identity)
        return [store.public_job(row) for row in c.execute("SELECT * FROM jobs WHERE project_id=? AND kind='train' AND status='succeeded' ORDER BY created DESC", (identity,))]


@app.get('/api/jobs/{identity}/metrics', dependencies=[Depends(authenticated)])
def metrics(identity: str):
    with store.db() as c:
        maximum = c.execute('SELECT COALESCE(MAX(step),0) FROM metrics WHERE job_id=?', (identity,)).fetchone()[0]
        stride = max(1, maximum // 1000)
        return [dict(row) for row in c.execute('SELECT step,loss FROM metrics WHERE job_id=? AND (step % ? = 0 OR step=1 OR step=?) ORDER BY step', (identity, stride, maximum))]


@app.post('/api/jobs/{identity}/cancel', dependencies=[Depends(authenticated)])
def cancel(identity: str):
    with store.db() as c:
        c.execute('BEGIN IMMEDIATE')
        row = c.execute('SELECT * FROM jobs WHERE id=?', (identity,)).fetchone()
        if not row:
            raise HTTPException(404, 'Job not found.')
        if row['status'] not in {'queued', 'running'}:
            raise HTTPException(409, 'Job has already finished.')
        if row['status'] == 'queued':
            c.execute("UPDATE jobs SET status='cancelled',cancel=1,updated=? WHERE id=?", (time.time(), identity))
            if row['kind'] == 'extract':
                c.execute("UPDATE documents SET state='failed',error='Extraction cancelled' WHERE id=?",
                          (json.loads(row['config'])['document_id'],))
        else:
            c.execute('UPDATE jobs SET cancel=1 WHERE id=?', (identity,))
    return {'ok': True}


def completed_model(c, identity):
    row = c.execute("SELECT * FROM jobs WHERE id=? AND kind='train' AND status='succeeded'", (identity,)).fetchone()
    if not row:
        raise HTTPException(404, 'Completed model not found.')
    return row


@app.get('/api/models/{identity}/download', dependencies=[Depends(authenticated)])
def download(identity: str):
    with store.db() as c:
        completed_model(c, identity)
    path = store.DATA / 'models' / (identity + '.zip')
    if not path.is_file():
        raise HTTPException(404, 'Model archive is missing.')
    return FileResponse(path, filename=f'studio-model-{identity[:8]}.zip', media_type='application/zip')


class Generate(BaseModel):
    prompt: str = Field(min_length=1, max_length=16000)
    max_new_tokens: int = Field(default=128, ge=1, le=512)


@app.post('/api/models/{identity}/generate', status_code=202, dependencies=[Depends(authenticated)])
def generate(identity: str, body: Generate):
    with store.db() as c:
        c.execute('BEGIN IMMEDIATE')
        row = completed_model(c, identity)
        try:
            job = store.enqueue(c, row['project_id'], 'generate', {**body.model_dump(), 'model_id': identity})
        except ValueError as exc:
            raise HTTPException(429, str(exc)) from exc
    return {'id': job}


static = Path(os.environ.get('STUDIO_STATIC', 'frontend/dist'))
if static.is_dir():
    app.mount('/', StaticFiles(directory=static, html=True), name='frontend')
