# Status

The pilot is being built, phase by phase, from `docs/PLAN.md`.

- `backend/`: the claims, policies, customers and handlers in SQLite, seeded from `data/` on first start, with operations to read them
- `agent/`: a hello-world agent
- `dashboard/`: one page that shows whether the backend is up

## Commands

- `npm run dev`: start the backend and the dashboard
- `npm run seed`: reset the database to 25 waiting claims
- `npm run check`: run every check
