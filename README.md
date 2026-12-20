# Local Model Studio

A self-hosted, full-stack application for turning your documents into a fine-tuned language model and running the result offline.

The application includes a responsive React UI, an authenticated FastAPI backend, persistent SQLite storage, and an isolated background compute worker. It is designed for **one administrator on one machine**, with one training or inference job running at a time.

## What you can do

- Organize documents and models into projects.
- Upload PDF, DOCX, TXT, Markdown, CSV, PNG, JPEG, WebP, or TIFF files.
- Extract text locally, review it, correct OCR errors, and delete unwanted documents.
- Fine-tune a configured causal language model with LoRA.
- Follow live progress, inspect training loss, and cancel queued or running jobs.
- Download a ZIP containing merged safetensors weights, model configuration, and tokenizer files.
- Test completed models in the local inference playground, or run an extracted export with the offline CLI.

There is no external training or inference service. The first base-model download needs internet unless the model is already cached. Images contribute **OCR text**, not visual understanding. Text-based PDFs work directly; scanned PDFs require OCR before upload. Legacy `.doc` files must be converted to `.docx`.

## Quick start with Docker

Requirements: Docker Engine/Desktop with Compose v2, enough disk space for the image, base models and exports, and sufficient RAM for the selected model. The default worker memory limit is 8 GB and the default model is SmolLM2 135M. Actual memory use depends on sequence length, model, and dataset.

1. Copy `.env.example` to `.env`.
2. Set `STUDIO_PASSWORD` to a unique password of at least 16 characters.
3. Build and start:

```sh
docker compose up --build -d
```

Open **http://localhost:8080** and sign in with your configured password. Use that exact hostname: the default allowed origin is `http://localhost:8080`.

```sh
docker compose ps
docker compose logs -f api worker
docker compose down
```

Data persists in the `studio-data` named volume. `docker compose down` keeps it. Do not use `down -v` unless you intend to erase the installation’s stored data.

The Docker image includes Tesseract for English image OCR. The default PyTorch installation is CPU-only. For NVIDIA training, select the PyTorch CUDA wheel index compatible with your driver in `TORCH_INDEX_URL`, install the NVIDIA Container Toolkit, and run:

```sh
docker compose -f compose.yaml -f compose.gpu.yaml up --build -d
```

GPU operation and Docker deployment must be validated on the intended host; they have not been exercised in the development environment used for this implementation.

## Run directly on Windows, Linux, or macOS

Use Python 3.12 and Node.js 22. Install Tesseract separately for image OCR.

```sh
python -m venv .venv
# Activate .venv using the command for your shell.
python -m pip install -r requirements.txt
cd frontend
npm ci
npm run build
cd ..
python -m server.launch
```

The launcher starts the API and worker, serves the built UI, and binds to loopback. If `.env` does not exist and no password is supplied through the environment, it creates `.env` with a random password. Read `STUDIO_PASSWORD` in that file to sign in. Stop the launcher with Ctrl+C. For long-running deployments, use Compose rather than the convenience launcher.

On Windows, after dependencies and the frontend are built:

```powershell
.\scripts\start.ps1
```

This script selects `.venv\Scripts\python.exe`, then the workspace’s portable `.tools\python\python.exe` if present, then Python on PATH. The `.tools` folder is a development convenience and is not committed or required on other machines.

## Training workflow

1. **Create a project.** Each project has its own documents, jobs, and model library.
2. **Prepare the dataset.** Upload files, wait for extraction, then use **Review text** to inspect and edit the result. Uploads are limited to 20 MB per file.
3. **Configure training.** Choose a base model, epochs, sequence length, and learning rate. Start small until you know your hardware’s capacity.
4. **Start the run.** The server snapshots all nonempty, ready documents. Later document edits do not alter an existing run. Training datasets are limited to 2 million characters.
5. **Monitor progress.** Jobs persist across page refreshes. The worker processes one job at a time; inference shares the queue with extraction and training. Up to 20 queued/running jobs are accepted.
6. **Export and evaluate.** Download the completed model or open the playground. Test unseen prompts; training loss is not an accuracy score.

Training uses float32 base weights, batch size one, LoRA rank 8, and merged exports. It does not use quantization. Model downloads may take time. A missing dependency, insufficient RAM/VRAM, unavailable model, or time limit produces a visible failed job. Detailed diagnostics are stored in the server’s `data/logs/<job-id>.log`.

## Run an exported model offline

Extract the downloaded ZIP into a folder such as `my-model`. Install the Python dependencies on the destination machine before disconnecting, and copy `offline.py` and `training.py` there.

```sh
python offline.py ./my-model --prompt "Explain this topic" --max-new-tokens 128
```

The CLI sets Hugging Face offline mode and loads local files only. The export is self-contained: the original base-model folder is not needed. It is a **Transformers model package**, not an executable, GGUF file, or direct Ollama import. The web playground uses completed models already stored on the server; importing arbitrary model ZIPs into the UI is not implemented.

## Architecture

```mermaid
flowchart LR
  UI[React + TypeScript UI] --> API[FastAPI / authenticated API]
  API --> DB[(SQLite WAL: projects, documents, sessions, jobs)]
  API --> Files[Local upload and model storage]
  Worker[Single worker supervisor] --> DB
  Worker --> Child[Isolated job subprocess]
  Child --> OCR[Document extraction / Tesseract]
  Child --> Train[PyTorch + Transformers + PEFT]
  Child --> Files
  Child --> DB
```

| Path | Purpose |
| --- | --- |
| `frontend/` | React UI, styles, build configuration, browser tests |
| `server/api.py` | Authentication, validation, projects, documents, jobs, exports |
| `server/store.py` | SQLite schema and persistent queue |
| `server/worker.py` | Queue supervisor, cancellation, heartbeat, time limits |
| `server/task.py` | Extraction, training, and inference job execution |
| `training.py` | LoRA training, merged export, local generation |
| `ingestion.py` | PDF/DOCX/text extraction, OCR, token blocks |
| `offline.py` | Offline model CLI |
| `tests/` | Backend and actual tiny-model round-trip tests |
| `compose.yaml`, `Dockerfile` | Container deployment |
| `deploy/nginx.conf` | Example HTTPS reverse proxy |
| `docs/OPERATIONS.md` | Configuration, backups, recovery, deployment guidance |

The original Streamlit prototype remains in `app.py` for reference. It is not the full-stack entry point and Streamlit is not installed by the production requirements.

## Security and deployment

- HTTP-only, SameSite session cookies with 12-hour expiration and server-side logout.
- Constant-time password comparison, hashed random session tokens, and login rate limiting.
- Exact origin validation for state-changing requests and security response headers.
- Configured model allowlist, safetensors-only model loading, and remote custom code disabled.
- Non-root containers, dropped capabilities, read-only container filesystems, resource limits, and loopback-only published port.
- Persistent worker heartbeat and process isolation for compute jobs.

For access beyond your machine, configure HTTPS using the supplied reverse-proxy example, set `STUDIO_ORIGIN` to the exact HTTPS origin, and set `STUDIO_SECURE_COOKIE=true`. Keep the API bound to loopback. This is a single-admin deployment, not a multi-tenant SaaS platform. See [operations guidance](docs/OPERATIONS.md) before exposing it remotely.

## Development and verification

```sh
python -m pip install -r requirements.txt -r server/requirements-dev.txt
python -m pytest -q
cd frontend
npm ci
npm run build
npx playwright install chromium
npm run test:e2e
npm audit --audit-level=high
cd ..
python -m pip_audit
```

Browser tests start a temporary real API and worker with a tiny local model, without downloading a base model. They exercise document extraction/editing, real training, export download, local inference, page reload persistence, authentication, and mobile layout. Set `STUDIO_PYTHON` to a Python executable if `python` is not on PATH.

Validation performed on this implementation:

- **19 backend/ML tests passed**, including actual LoRA training, merging, ZIP export, local generation after removing the source model files, worker restart recovery, and subprocess cancellation.
- **2 browser tests passed**, including the full workflow above and desktop/mobile overflow checks.
- TypeScript checking and the optimized frontend build passed.
- npm and Python dependency audits reported no known vulnerabilities after updates.
- Desktop and mobile screenshots were visually reviewed.

These checks demonstrate a working local application. They do not establish model quality, large-model capacity, CUDA compatibility, or production load tolerance. Docker and GPU acceptance tests remain deployment-host checks. CI is provided for backend tests, browser tests, audits, and image builds.

## Current boundaries

This application fine-tunes existing text models. It does not train a foundation model from scratch, learn visual content directly, automatically turn documents into an instruction dataset, or provide retrieval-based document question answering. There is no checkpoint resume, multi-user RBAC, distributed training, automatic quality evaluation, model ZIP import, or GGUF conversion.

Running jobs interrupted by worker restart are marked failed; queued jobs remain available. Completed models remain listed even after they fall outside the last 100 jobs shown in history. Failed/cancelled runs can leave partial artifacts; retention is an operator responsibility. Respect the base model’s license and review sensitive training data before sharing weights.
