# Backend

FastAPI REST API with PostgreSQL RLS context propagation. Pending SQL migrations run automatically during API startup.

```bash
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

For a UI on another machine, set the frontend build-time API URL to the backend's LAN address, for example:

```bash
VITE_API_URL=http://10.0.0.250:8000 npm run dev -- --host 0.0.0.0
```

Set `CORS_ORIGINS` to the exact browser origin when possible (for example `http://10.0.0.42:5174`), then restart the backend. `CORS_ORIGINS=*` is also supported for development. Ensure TCP port 8000 is reachable through the backend machine's firewall.

The tenant-management API requires a bearer session obtained from `/management/auth/login`. The global administrator username comes from `TENANT_ADMIN_USERNAME` and its password is `AUTH_SECRET`; these credentials are not stored in PostgreSQL. Tenant-admin management queries intentionally bypass application RLS and should not be exposed publicly.
