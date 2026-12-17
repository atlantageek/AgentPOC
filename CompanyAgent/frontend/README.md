# Frontend

Svelte/Vite workspace shell for CompanyAgent.

```bash
cd frontend
npm install
cp .env.example .env
# Set VITE_USER_ID to a UUID present in the users table.
npm run dev
```

The main UI uses the user's single tenant and lists its RLS-filtered projects. Tenant administration is a separate app:

```bash
cd frontend/tenant-management
npm install
npm run dev
```

It runs on port `5174`. The management app is intentionally unsecured during development.
