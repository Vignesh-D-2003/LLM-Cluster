# Setup

The application now uses React, FastAPI, and a persistent background worker.

See [README.md](README.md) for Docker and native installation, the complete training workflow, offline inference, and verification commands. See [docs/OPERATIONS.md](docs/OPERATIONS.md) for server configuration and backups.

For this prepared Windows workspace, launch with:

```powershell
.\scripts\start.ps1
```

Then open http://localhost:8080. The workspace password is `STUDIO_PASSWORD` in `.env`. The launcher generates that file with a random password if it is absent.
