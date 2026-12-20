# Operating Local Model Studio

## Supported topology

One server, one administrator, one SQLite database on local disk, and one compute worker. Do not place SQLite on a network filesystem or scale the worker supervisor horizontally. A file lock prevents a second supervisor from claiming the same data directory. Each job runs in a child process so failures and cancellation release model memory.

Docker Compose is the supported service supervisor. The native launcher is for local use. The API and worker share `/data`; neither service requires root. The browser UI is served by the API from the production build, so no development server is exposed.

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `STUDIO_PASSWORD` | Required | Workspace password, at least 16 characters |
| `STUDIO_ORIGIN` | `http://localhost:8080` | Exact browser origin allowed for mutations |
| `STUDIO_SECURE_COOKIE` | `false` | Set `true` when serving HTTPS |
| `STUDIO_DATA` | `./data` (Docker: `/data`) | Persistent database, files, logs, models |
| `STUDIO_STATIC` | `frontend/dist` | Built frontend directory |
| `STUDIO_MODELS` | SmolLM2 135M and 360M IDs | Comma-separated model IDs or trusted local folders |
| `HF_HOME` | Hugging Face default (Docker: `/data/cache`) | Base-model download cache |
| `WORKER_MEMORY` | `8g` | Compose worker memory limit |
| `OMP_NUM_THREADS` | `4` in Compose | CPU thread count |
| `TORCH_INDEX_URL` | PyTorch CPU wheel index | Docker build-time wheel source |

For native deployments, either export variables in the shell or use `python -m server.launch`, which loads `.env`. Calling Uvicorn or the worker directly does not load `.env` automatically. Keep environment files out of version control and restrict their filesystem permissions. The password is not printed in application logs.

All administrators share one account and permission scope. There is no organization separation or per-project authorization. Do not use this deployment to host mutually untrusted users.

## Remote access

The Compose port is published only to `127.0.0.1`. Use the example in `deploy/nginx.conf` on the same host, replace its hostname/certificates, and configure:

```dotenv
STUDIO_ORIGIN=https://studio.example.com
STUDIO_SECURE_COOKIE=true
```

Recreate the API after changes: `docker compose up -d --force-recreate api`. The proxy limits request bodies to 20 MB and rate-limits login. The application also enforces upload limits, cookie authentication, and exact origin checks. The API ignores proxy client-IP headers by default, so its own login rate limit is shared by users behind the proxy; the proxy supplies per-client limiting.

Use only trusted base models. The allowlist is an operator setting, not a public model search. Remote custom model code is disabled and model weights must use safetensors. Maintain current dependencies and OS packages; an audit result is a point-in-time check, not a permanent guarantee.

## Health and diagnostics

- `GET /api/health` checks API/database responsiveness without exposing workspace data.
- The authenticated `/api/session` reports whether the worker heartbeat is fresh.
- `python -m server.healthcheck` checks the worker heartbeat.
- Container logs report API requests and worker job IDs, without request bodies or passwords.
- Full job tracebacks are written to `/data/logs/<job-id>.log`. They may include local paths or model details; keep them private.
- Training progress and sampled loss data are available in the UI. The API returns at most roughly 2,000 chart points to keep long runs manageable.

Worker time limits are 5 minutes for extraction, 10 minutes for inference, and 24 hours for training. Cancellation stops a running subprocess. An abrupt worker/container interruption marks active jobs failed when the worker restarts; queued jobs are retained. Resume from checkpoints is not implemented. Start a new run after correcting the cause.

The healthcheck reports an unhealthy worker but Docker does not restart a merely unhealthy process automatically. Monitor container health and restart an unresponsive worker after reviewing its logs.

## Storage, backup, and restore

The data directory contains:

```text
studio.db        projects, extracted text, sessions, jobs and metrics
studio.db-wal    SQLite write-ahead log while services are active
uploads/         original uploaded files
models/          merged model folders and ZIP archives
logs/            job diagnostics
cache/           downloaded base models (Docker)
```

Dataset snapshots are stored inside job configuration records. Deleting a source document removes its upload and current text, but does not erase previous job snapshots or trained weights. Exports can memorize sensitive input. Account for all these copies when applying a data-retention policy.

To back up a deployment:

1. Stop API and worker with `docker compose stop` so database and files form a consistent snapshot. Avoid stopping during an important training run, because it cannot resume.
2. Back up the entire `studio-data` volume using your host/volume backup tooling, together with the deployment configuration and image version. Protect `.env` separately as a secret.
3. Restart with `docker compose start`.
4. Periodically restore into an isolated installation and verify documents, exported model downloads, and local generation.

For native deployments, stop the launcher and back up the complete `data/` directory. Restore while both services are stopped. Restore to the same application schema version first; the current schema version is 1. No automatic migration framework for future schema changes is provided yet.

No automatic storage cleanup is enabled. Monitor free space and retain enough room for base weights, merged weights, and ZIPs. Failed or cancelled exports may leave partial folders; inspect the corresponding terminal job state before manually removing those files. Preserve completed model paths referenced by the database.

## Acceptance before operational use

The repository includes automated tests and CI. On the actual host, additionally verify:

1. Container build/start and both healthchecks.
2. Intended PDF, DOCX, and image OCR samples; install additional Tesseract language packs if needed.
3. A short run with the intended base model and realistic sequence length.
4. Cancellation and service-restart behavior.
5. ZIP download and generation on the intended offline destination.
6. Backup/restore, available disk/RAM/VRAM, and HTTPS configuration if remotely accessible.
7. Model quality on held-out examples and rights to redistribute the selected base model.

The completed development tests cover actual tiny-model CPU training and browser workflows. Large datasets, large models, CUDA, Linux containers, and production load still require host-specific acceptance tests.
