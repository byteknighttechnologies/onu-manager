# ONU Manager

CPE manager for UBNT UFIBER via UISP APIs and Calix E7 EXA OLTs via SSH, backed by PostgreSQL.

## Stack
- Application: onu_manager (Python web application in app/)
- Database: onu_postgres (PostgreSQL)

## Deployment
1. Copy .env.example to .env and fill in database, UISP, and OLT credentials.
2. Start the stack:

    sudo docker compose up -d --build
