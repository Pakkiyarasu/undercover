# Tech stack

- `backend/`: FastAPI and SQLite. Every API operation has an `operation_id`, a one-line docstring and no optional inputs. Paying a claim is a separate operation that takes the amount. `main.py` holds the app and the claim operations, `runs.py` the operations on runs, `claims.py` the rules that move and pay a claim, and `documents.py` the sections of the wording and the manual.
- `agent/`: two agents built with LangChain's `create_agent` on OpenRouter, reaching claims, runs and instructions only through the backend's API.
  - `queue_agent.py` runs the queue. Its tools list the claims, write the to-do list and hand a claim to a claim agent. An `after_agent` middleware sends it back to work, at most twice, if it stops with a claim missed or an item open. `max_concurrency` keeps it to one claim at a time.
  - `claim_agent.py` works one claim. Its entry point takes a claim id and a thread id, settles the claim however the work ends, and returns a one-line report.
  - `api.py` calls the backend and `model.py` sets up the model: `deepseek/deepseek-v4.1-flash` with low reasoning effort by default, or the model in the environment variable `MODEL_NAME` if set, such as `openrouter/free`.
- `dashboard/`: React, Vite and TypeScript.
- `e2e/`: Playwright tests.
- `data/`: the business data the backend starts from. The agent never sees `data/evals/`, which holds the answer key.

Python 3.12 with uv, all in the root `pyproject.toml`. Node 26. The OpenRouter key is `OPENROUTER_API_KEY` in `.env`.
