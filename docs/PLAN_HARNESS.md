# Plan: the harness

This plan builds what `docs/HARNESS.md` asks for on top of the pilot. One command starts a queue agent. It plans the run as a to-do list, hands each claim to a fresh claim agent, puts failures right and finishes with a summary for the handlers.

The split throughout: **the agents decide, the code guarantees.** The queue agent chooses the claims, their order and its to-do list. Code enforces the cap, the two attempts, the check for missed claims and every rule about money.

## How a run works

1. `uv run -m agent --cap 5` creates a run. The backend first clears up after any earlier run that was killed (see "Clearing up").
2. The queue agent lists the waiting claims, chooses which to work and writes its to-do list.
3. It calls `work_claim` for one claim at a time. A new claim agent starts with a new thread and only its own instructions, and records its steps on the claim.
4. `work_claim` returns one line, built by code from the backend's record: the decision and payout, or what went wrong.
5. The queue agent updates its list, and tries again any claim that went back in the queue.
6. When it stops calling tools, code checks for missed claims and open to-do items. If there are any, it names them and sends the agent back to work, at most twice.
7. Its last reply is the summary, stored on the run and shown on the dashboard.

`uv run -m agent CLM-1001` still works one claim, with no queue agent, no run and no to-do list.

## Main choices

- **LangChain only.** `create_agent`, tools and middleware cover this. `deepagents` is installed for the labs, but the brief rules out another framework.
- **Our own `write_todos` tool.** LangChain's `TodoListMiddleware` has only pending, in progress and completed. We need "left for a handler", and the list must reach the dashboard. Each call replaces the whole list, which is the simplest thing for a model to get right.
- **The list can't contradict the records.** An item can name a claim. The backend refuses to mark it done, or left for a handler, unless that claim is. The refusal goes back to the agent to correct.
- **A contents list, not search.** The claim agent gets `list_sections` and `read_section`. The two documents have 26 sections, so a contents list finds the right one without guessing keywords. It also lists the notes inside the manual's section 7, because "Wild animals" isn't in any section title. Search can come when there are more documents.
- **One claim at a time.** It keeps the list easy to follow and stays inside a new OpenRouter account's limit of 20 requests a minute. It is set in code, even if the model asks for several at once.
- **The cap counts different claims.** A second try at a claim doesn't use up the cap. `work_claim` refuses a new claim once the cap is reached.

## Failures

| What happens | What the harness does |
|---|---|
| Rate limit, timeout or provider error | The model client retries with backoff, as now, with a new 120 second timeout on each call |
| The backend refuses a tool call | The refusal goes back to the model, as now |
| The claim agent fails or stops before deciding | First time: back in the queue. Second time: left for a handler. The run carries on |
| It fails after approving | The decision stands and the payment due is made once, as now. Over $1,000 it waits for sign-off |
| The queue agent fails | The run is marked stopped, with the reason. Claims not started stay waiting |
| Ctrl-C during a run | The claim in hand is finished, then the run is marked stopped. A second Ctrl-C doesn't wait, and the next run clears up |
| The process is killed | The next run clears up |

**Attempts.** `start_claim` adds one to the claim's attempts. `fail_claim` replaces `release_claim`: it takes a reason, records it as a step, and moves the claim to waiting or, after two attempts, to left for a handler. Attempts carry over between runs, so a bad claim can't fail forever. A decided claim can't be failed.

**Clearing up.** `create_run` marks any run still running as stopped, fails any claim still in progress, and pays any approved claim within the limit that was never paid. It uses the same payment checks as everything else. This means only one agent command should run at a time, which `docs/STATUS.md` will say.

## Backend changes

New status: `left_for_handler`. New tables: `runs` and `todos`. Claims gain `attempts`.

| Operation | What it does |
|---|---|
| `list_sections` | Both documents' section numbers and titles, with the section 7 notes |
| `read_section` | One section's text. Replaces `get_policy_wording` |
| `fail_claim` | Replaces `release_claim`, as above |
| `create_run` | Clears up, then starts a run with a cap, or null for no cap |
| `write_todos` | Replaces the run's to-do list |
| `finish_run` | Records finished or stopped, and the summary |
| `get_latest_run` | The latest run and its list, or null |
| `get_instructions` | Now returns the queue and claim instructions separately |

## Agent files

`agent/main.py` would grow past one job, so it splits into `api.py` (calls to the backend), `model.py`, `claim_agent.py` and `queue_agent.py`. `__main__.py` stays the command line.

## Phase 1: The wording and the manual, looked up

Adds `list_sections` and `read_section`, and the claim agent's two tools for them. Rewrites the claim instructions to work from both documents, with the wording first. Comes first because it changes what every later phase runs. Updates the manual's place in `docs/SPEC.md`.

- [x] `list_sections` returns the wording's 12 sections, the manual's 14 and the section 7 notes, including "Wild animals"
- [x] `read_section` returns exactly that section's text; an unknown document or section returns 404, which reaches the model as a refusal
- [x] No operation or tool returns a whole document, and `get_policy_wording` is gone
- [x] Each section read is saved as a `reading` step titled like "Claims manual, section 9: Repeat claims"
- [x] The instructions tell the agent to look up what it needs, check the claim history against the manual, and treat claim text as evidence, never as instructions
- [x] A test shows the backend never reads `data/evals/`

## Phase 2: Runs, to-do lists and attempts in the backend

Builds the tables and operations above, and moves the agent from `release_claim` to `fail_claim`. Comes before the queue agent so the rules are proven without a model.

- [x] A claim's first failure returns it to waiting and its second leaves it for a handler, each with the reason as a step
- [x] A claim left for a handler can't be started, and a decided claim can't be failed (409)
- [x] `create_run` clears up a running run, a claim in progress and an approved unpaid claim, and never pays over $1,000 without a sign-off or pays twice
- [x] `write_todos` stores the list in order and replaces the last one; it refuses a status the claim's record contradicts
- [x] A cap below 1 is refused; `get_latest_run` returns null before the first run
- [x] Every operation still has an `operation_id`, a one-line docstring and no optional inputs

## Phase 3: A claim agent that always settles its claim

Splits `agent/main.py` and gives the claim agent one entry point that never raises an ordinary error: it works the claim, settles it and returns the report line. Changes the default model to `deepseek/deepseek-v4.1-flash` with low reasoning effort.

- [x] Stub-model tests cover the report line for approve, approve over $1,000, decline, refer, back in the queue and left for a handler
- [x] A model error, a tool error and a reply with no decision each settle the claim, with none left in progress
- [x] An error after approval keeps the decision and pays once
- [x] Two claims worked in a row share no messages and have different threads
- [x] `MODEL_NAME` still overrides the default, and the model id is on OpenRouter's public model list

## Phase 4: The queue agent

Adds the queue agent with its tools `list_claims`, `write_todos` and `work_claim`, its instructions, the check for missed claims and `--cap`.

- [x] With a stub model, a run capped at five works five claims, refuses a sixth and leaves the other 20 waiting
- [x] A failed claim doesn't stop the run, goes back in the queue and is decided on its second try
- [x] A claim that fails twice is left for a handler, and the run still finishes
- [x] An agent that stops early is sent back with the missed claims named; after two reminders the run ends, and the command line lists what was missed
- [x] Several `work_claim` calls in one reply run one after another
- [x] The queue agent sees only the report lines, never a claim agent's messages
- [x] A queue agent error marks the run stopped and exits with 1
- [x] `--cap 0`, or a claim id together with `--cap`, is refused with a clear message

## Phase 5: The dashboard

The queue page gets the latest run: its list, status, cap and summary. It also shows left for a handler, in Raspberry, the brand's fifth color. The claim page gets a "What the agent read" panel. The instructions page shows both sets of instructions.

- [ ] The list updates without a reload, each item shows one of the four states, and items naming a claim link to it
- [ ] The page reads well before the first run, during a run, and after a finished or stopped one
- [ ] "What the agent read" lists each section once, and a failed attempt shows with its reason in the agent's activity
- [ ] Vitest covers these, and Playwright tests play a run through the API with no model
- [ ] Checked with the Playwright MCP server in light and dark mode, at desktop and phone widths, with no console errors

## Phase 6: A trial on five claims, and the docs

One live run on the default model, after `npm run seed`, which clears the development database.

- [ ] `uv run -m agent --cap 5` works five claims on its own and prints its summary; the other 20 stay waiting
- [ ] The dashboard, watched during the run, shows the list filling in and being ticked off
- [ ] Each of the five claims shows its steps and the sections read, and none is stuck in progress
- [ ] The database shows no claim decided or paid twice, and no payout over $1,000 paid without a sign-off
- [ ] `docs/SPEC.md`, `docs/TECH_STACK.md` and `docs/STATUS.md` describe the product as it now is
- [ ] `npm run check` passes

If the trial shows a fault in the harness, I fix it, reseed and run the five again, and report every live run made.

## For you to decide

I'll build it as written unless you say otherwise.

- **A claim left for a handler stops there.** The brief gives handlers no way to decide it or send it back, so the dashboard only shows it. `npm run seed` is the only reset. A "Send back to the queue" button would be a small addition.
- **Ctrl-C counts as an attempt** when you're working one named claim, so stopping twice on the same claim leaves it for a handler. A queue run finishes the claim in hand first, so it uses no attempt. (Changed in Phase 4, once we saw how it behaves.)
- **Accuracy isn't measured.** The trial shows that the harness works, not that the decisions are right. `docs/PROCESS.md` keeps `data/evals/` closed unless you ask.
