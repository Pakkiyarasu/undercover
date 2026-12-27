# Status

The pilot is being built, phase by phase, from `docs/PLAN.md`.

- `backend/`: the claims, policies, customers and handlers in SQLite, seeded from `data/` on first start, with operations to read them, to start, decide and pay a claim, and to sign one off. It blocks a payment over $1,000 until a handler signs off
- `agent/`: a hello-world agent
- `dashboard/`: one page that shows whether the backend is up

## Commands

- `npm run dev`: start the backend and the dashboard
- `npm run seed`: reset the database to 25 waiting claims
- `npm run check`: run every check
