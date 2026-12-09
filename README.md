# ONU Manager

A containerized multi-vendor Optical Network Unit (ONU/ONT) management, provisioning, and telemetry portal supporting **Ubiquiti UFiber** (via UISP REST APIs) and **Calix E7 EXA OLTs** (via SSH), backed by **PostgreSQL**.

---

## Features

### Ubiquiti UFiber (UISP REST API v2.1)
- **Monitoring & Telemetry:**
  - **Status & Telemetry:** Real-time ONU status, operating mode, RX optical power (`dBm`), experience score, and a **Quick Actions Toolbar** for toggling **Bridge Mode**, **Router Mode**, or triggering a remote **Reboot ONU**.
  - **OLT Infrastructure:** Live network-wide OLT status dashboard showing online reachability, site assignment, management IP/subnet, and hardware model across all UISP Fiber OLTs.
- **Provisioning & Adoption:**
  - **Bulk Auto-Adopt:** Scans UISP network topology for unassigned/pending ONUs, resolves parent OLT sites automatically, and supports one-click **Auto-Adopt All Pending ONUs**.
  - **Authorize / Move Site:** Authorizes new ONUs or migrates existing ONUs to an auto-detected or manually selected parent OLT site.
- **Network & VLAN Config:**
  - **Mode & WAN Credentials:** Switches between transparent L2 Bridge Mode and Router Mode, and configures IPv4 WAN mode (e.g., DHCP) and IPv6 WAN state (supported on firmware `4.8.0` and above).
  - **WAN & LAN Service VLAN:** Sets explicit WAN VLAN IDs (Router Mode) and configures per-port LAN service VLANs with Access (untagged native PVID) or Tagged VLAN mappings.
  - **Wi-Fi Radio Info:** Displays integrated Wi-Fi 6 radio capability and UISP controller management status.

### Calix E7 EXA (Read-Only ONT Telemetry & Registry via SSH)
- **ONT Inspection & Telemetry:** Queries ONT status, hardware profile, RX optical power (`dBm`), experience score, parent OLT target info, active ONT alarms, and historical alarm/event logs, with remote **Reboot ONT** and **Refresh Telemetry** actions.
- **Provisioned ONTs:** Searchable, paginated local database table of synced Calix ONTs filterable by chassis, serial number, or subscriber ID with one-click inspection.
- **Discovered Unassigned ONTs *(Experimental)*:** Lists newly discovered, unassigned ONTs detected across registered Calix OLTs.
- **Calix OLT Registry:** Register multiple Calix E7 OLT chassis targets with Fernet-encrypted SSH credentials (`ENCRYPTION_KEY`) and run on-demand **Sync ONTs** and **Sync Logs & Events** jobs to persist inventory and event history in PostgreSQL.

## Authentication, User Management & UI Updates
- **Authentication & RBAC (`app/auth.py`, `app/templates/login.html`)**: Added persistent SQLAlchemy `app_users` storage (`username`, `password_hash`, `role`) using salted `scrypt` hashing (`hashlib.scrypt`) and `hmac.compare_digest` verification, automatic startup table creation/seeding of `admin` via `ADMIN_PASS` (defaulting to `changeme123`), HMAC-SHA256 signed `HttpOnly` cookies (`onu_manager_sid`, 7-day TTL) signed with `ENCRYPTION_KEY`, and `/api/*` auth middleware + `require_admin` protection on `/api/users/*`.
- **Header Controls & User Management Modal (`app/templates/index.html`)**: Moved authentication controls into the top header bar with a user/role badge, **Users** modal (create `tech`/`admin` users, reset passwords, delete non-`admin` users), and **Sign Out**.
- **Light & Dark Mode (`app/templates/index.html`, `app/templates/login.html`)**: Added a persistent light/dark mode toggle (`onuTheme` in `localStorage`) using CSS variables and `[data-theme="dark"]` across the login page, dashboard, and Users modal.
- **UISP Token Caching & Multi-Worker Runtime (`app/drivers/ufiber.py`, `docker-compose.yml`, `app/main.py`)**: Cached UISP session tokens in memory (`CACHED_UISP_TOKEN`, 3,600s TTL) across `UbiquitiUFiberDriver` instances, ran 4 Uvicorn workers (`--workers 4`), and ensured `calix_router` is registered once under `require_auth`.
- **Environment Variable**: `ADMIN_PASS` (optional, default `changeme123`) sets the initial password for a newly seeded `admin` user when no `admin` user exists in `app_users`.

---

## Tech Stack

- **Backend:** Python, FastAPI (`app/main.py`, `app/calix_routes.py`)
- **Device Drivers:** UISP v2.1 REST API client (`app/drivers/ufiber.py`) & Calix E7 SSH driver (`app/drivers/calix.py`)
- **Database:** PostgreSQL 16 (`postgres:16-alpine` with persistent volume `postgres_data`)
- **Frontend:** Single-page vendor-switchable HTML/JS dashboard (`app/templates/index.html`)
- **Containerization:** Docker & Docker Compose

---

## Project Structure

```text
onu-manager/
├── app/
│   ├── main.py              # FastAPI application entrypoint & UISP routes
│   ├── calix_routes.py      # Calix E7 EXA OLT registry, sync, and ONT telemetry routes
│   ├── database.py          # SQLAlchemy / PostgreSQL session & engine setup
│   ├── models.py            # Database models & Fernet credential encryption helpers
│   ├── drivers/
│   │   ├── base.py          # Abstract driver interface
│   │   ├── ufiber.py        # UISP v2.1 REST API client for Ubiquiti UFiber ONUs
│   │   └── calix.py         # SSH driver for Calix E7 EXA ONT telemetry & inventory
│   └── templates/
│       └── index.html       # Unified Ubiquiti & Calix management dashboard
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
| `ENCRYPTION_KEY` | Yes | Valid Fernet key used to encrypt/decrypt stored Calix OLT SSH credentials |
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
> *(Warning: Changing `ENCRYPTION_KEY` on an existing database will prevent previously registered Calix OLT credentials from decrypting.)*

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
