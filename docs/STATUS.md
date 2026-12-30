# Status

The pilot in `docs/PLAN.md` and the harness in `docs/PLAN_HARNESS.md` are built. The agent has not been scored against the handlers' decisions.

- `backend/`: the claims, policies, customers and handlers in SQLite, seeded from `data/` on first start, with operations to read them, to start, decide, fail and pay a claim, to sign one off, and to keep the agent's runs and their to-do lists. A claim that fails twice is left for a handler. It blocks a payment over $1,000 until a handler signs off
- `agent/`: the queue agent, which plans a run as a to-do list, hands each claim to a fresh claim agent and finishes with a summary; code enforces the cap and sends it back, up to twice, for a claim it missed. The claim agent reads a claim, its policy, the claim history and the sections of the policy wording and the claims manual it needs, decides the claim and pays it. A claim it fails to decide goes back in the queue once, then is left for a handler
- `dashboard/`: the claims queue with the latest run, its to-do list and its summary; each claim with its decision, the sections the agent read and its steps as they happen; and the agent's instructions for running the queue and for working a claim, read only. Handlers sign off payouts over $1,000 on the claim's page
- `e2e/`: Playwright tests of the dashboard, on ports 8100 and 5273 with a database of their own, so they can run beside `npm run dev`

## Commands

- `npm run dev`: start the backend and the dashboard
- `uv run -m agent`: run the queue, working every waiting claim
- `uv run -m agent --cap 5`: run the queue for at most five claims, leaving the rest waiting
- `uv run -m agent CLM-1001`: work one waiting claim
- `npm run seed`: reset the database to 25 waiting claims, which clears every decision and payment
- `npm run check`: run every check

The agent's commands need the backend running. A new OpenRouter account is limited to 20 requests a minute, so the full queue takes several minutes. Run one of them at a time, because a new run first puts back any claim still in progress and marks an unfinished run stopped. Ctrl-C finishes the claim in hand and then stops the run. Run `npm run seed` after pulling a change to the database's tables.
