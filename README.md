# ONU Manager

A containerized Optical Network Unit (ONU) provisioning, diagnostics, and subscriber management portal for **Ubiquiti UFiber** (via UISP REST APIs) and **Calix E7 EXA OLTs** (via SSH), backed by **PostgreSQL**.

---

## Features

- **Ubiquiti UFiber Management & Auto-Adoption (UISP):** Full lifecycle management via UISP REST APIs, including **auto-adoption of pending ONUs**, optical signal checks, Wi-Fi/CPE configuration, and connectivity diagnostics.
- **Calix E7 EXA Read-Only Visibility (SSH):** Safe, non-destructive read-only inspection of Calix E7 EXA OLT chassis, PON ports, ONU inventory, and optical levels over SSH.
- **Encrypted Chassis Credentials:** OLT SSH credentials are stored encrypted at rest in PostgreSQL using symmetric Fernet encryption (`ENCRYPTION_KEY`).
- **Health-Checked Container Stack:** Orchestrated with Docker Compose using `postgres:16-alpine` with built-in `pg_isready` health checks before starting the application service.

---

## Tech Stack

- **Backend:** Python, FastAPI (`app/main.py`, `app/calix_routes.py`)
- **Device Drivers:** Custom UISP API driver (`app/drivers/ufiber.py`) & Calix E7 SSH driver (`app/drivers/calix.py`)
- **Database:** PostgreSQL 16 (`postgres:16-alpine` with persistent volume `postgres_data`)
- **Frontend:** Server-rendered HTML/JS portal (`app/templates/index.html`)
- **Containerization:** Docker & Docker Compose

---

## Project Structure

```text
onu-manager/
├── app/
│   ├── main.py              # FastAPI application entrypoint & UISP routes
│   ├── calix_routes.py      # Calix E7 EXA OLT API endpoints
│   ├── database.py          # SQLAlchemy / PostgreSQL session & engine setup
│   ├── models.py            # Database models & credential encryption helpers
│   ├── drivers/
│   │   ├── base.py          # Abstract driver interface
│   │   ├── ufiber.py        # UISP v2.1 REST API client for UFiber ONUs
│   │   └── calix.py         # Read-only SSH inspection driver for Calix E7 EXA OLTs
│   └── templates/
│       └── index.html       # Web management dashboard
├── Dockerfile               # Application container definition
├── docker-compose.yml       # App + PostgreSQL service orchestration
├── requirements.txt         # Python dependencies
├── .env.example             # Environment variable template
└── LICENSE                  # MIT License
```

---

## Quick Start & Deployment

### 1. Clone the Repository
```bash
git clone git@github.com:byteknighttechnologies/onu-manager.git
cd onu-manager
```

### 2. Configure Environment Variables
```bash
cp .env.example .env
chmod 600 .env
```

Populate `.env` with your environment settings:

| Variable | Required | Description |
| :--- | :---: | :--- |
| `POSTGRES_PASSWORD` | Yes | Password for the `onu_user` PostgreSQL database role |
| `DATABASE_URL` | Yes | PostgreSQL connection URI (e.g. `postgresql://onu_user:<password>@db:5432/onu_db`) |
| `ENCRYPTION_KEY` | Yes | Valid Fernet key used to encrypt/decrypt stored OLT credentials |
| `UISP_API_URL` | Yes | Base URL for UISP NMS API v2.1 (e.g. `https://<uisp-host>/nms/api/v2.1`) |
| `UISP_USERNAME` | Yes | UISP service account username |
| `UISP_PASSWORD` | Yes | UISP service account password |
| `UISP_API_TOKEN` | Yes | UISP API authentication token |
| `CALIX_USER` | No | Default SSH username for Calix E7 EXA OLTs |
| `CALIX_PASS` | No | Default SSH password for Calix E7 EXA OLTs |
| `CALIX_PORT` | No | SSH port for Calix E7 EXA OLTs (default: `22`) |

> **Generating a new Fernet key (for fresh deployments):**
> ```bash
> python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
> ```
> *(Warning: Changing `ENCRYPTION_KEY` on an existing database will prevent previously stored OLT credentials from decrypting.)*

### 3. Build and Start the Stack
```bash
sudo docker compose up -d --build
```

Verify both containers are running and healthy:
```bash
sudo docker compose ps
```

The portal will be accessible at **`http://<host-ip>:4000`**.

---

## License

This project is licensed under the [MIT License](LICENSE).
