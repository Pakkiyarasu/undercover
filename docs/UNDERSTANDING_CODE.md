# Understanding the code

A guided tour for someone learning Python, FastAPI, React and agents. It describes the code after the harness build (Week 1 Day 5). Keep the files open beside it as you read.

## 1. The big picture

UnderCover is three programs and one database file:

```
  You, in a terminal                         A handler, in a browser
        |                                              |
        | uv run -m agent                              | http://localhost:5173
        v                                              v
  +-------------+                              +---------------+
  |   agent/    |                              |  dashboard/   |
  |   Python,   |                              |  React,       |
  |   LangChain |                              |  TypeScript   |
  +-------------+                              +---------------+
     |        |                                        |
     |        |  HTTP: read, decide, pay               |  HTTP: read every 2 s,
     |        |                                        |  sign off
     |        +------------------+   +-----------------+
     |                           v   v
     v                      +-------------+
  OpenRouter                |  backend/   |         +---------------+
  (the AI model)            |  FastAPI    | <-----> | undercover.db |
                            +-------------+         | SQLite        |
                                   ^                +---------------+
                                   | starting records and documents
                                +-------+
                                | data/ |
                                +-------+
```

Three things to notice:

1. **The agent and the dashboard never talk to each other.** The agent writes to the backend, and the dashboard reads from it. That is how you can watch the agent work.
2. **Only the backend touches the database.** Everyone else has to ask it over HTTP.
3. **The rules about money are in the backend, not in the agent's prompt.** A model can make mistakes, so the backend refuses any payment that breaks the rules. The project's plan puts it this way: *the agents decide, the code guarantees*.

### Five words you need

| Word | Meaning here |
|---|---|
| **Claim** | A customer asking for money, such as `CLM-1001` |
| **Payout** | The amount the agent approves. Over $1,000 needs a handler's sign-off |
| **Run** | One go at the whole queue, started with `uv run -m agent` |
| **Step** | One recorded thing the agent did on a claim, such as calling a tool |
| **Attempt** | One try at a claim. After two failed attempts, it is left for a handler |

## 2. The life of a claim

Every claim has one `status`. Most of the code exists to move it safely along this path:

```
                 start                  decide
   waiting  ------------>  in_progress ---------------------------->  decided
      ^                     |   |   |                                    ^
      |  first failure      |   |   |  approved over $1,000              |
      +---------------------+   |   +------> waiting_for_sign_off -------+
                                |                             handler signs off
                                |  second failure
                                +----------> left_for_handler
```

The function `move()` in [claims.py](../backend/claims.py) guards every arrow. It checks the claim's current status first, and refuses if it's wrong. This is why a claim can't be decided twice: after the first decision, it is no longer `in_progress`.

"Decided" and "paid" are separate. A payment is a row in its own table.

## 3. The backend: Python and FastAPI

FastAPI turns Python functions into web addresses that other programs can call.

### How the files connect

An arrow means "imports from".

```
main.py  ------> runs.py ------> claims.py ------> models.py
   |                                                  (no imports from backend)
   +-----------> claims.py
   +-----------> documents.py ------> store.py ------> data/ and undercover.db
   +-----------> models.py
   +-----------> store.py             (runs.py also imports models.py and store.py)

seed.py  ------> store.py
```

| File | Its one job |
|---|---|
| [main.py](../backend/main.py) | Creates the app and defines the addresses for claims, policies, customers and instructions |
| [runs.py](../backend/runs.py) | The addresses for runs and to-do lists |
| [claims.py](../backend/claims.py) | The rules: how a claim moves, fails and gets paid |
| [models.py](../backend/models.py) | The shape of the data the backend accepts |
| [store.py](../backend/store.py) | The database: its tables, transactions and starting data |
| [documents.py](../backend/documents.py) | Splits the policy wording and claims manual into sections |
| [seed.py](../backend/seed.py) | A tiny command that resets the database |
| [instructions/](../backend/instructions/) | The two agents' prompts, as Markdown |

### One request, line by line

This is `decide_claim` from `main.py`, slightly shortened:

```python
@app.post("/api/claims/{claim_id}/decision", operation_id="decide_claim")
def decide_claim(claim_id: str, decision: Decision) -> Record:
    payout = cents(decision.payout)
    with transaction() as db:
        over_limit = payout > approval_limit(db)
        after = "waiting_for_sign_off" if over_limit else "decided"
        move(db, claim_id, "in_progress", after)
        db.execute("INSERT INTO decisions VALUES (?, ?, ?, ?, ?, ?)", (...))
        return claim_view(db, claim_id)
```

- **`@app.post(...)`** is a *decorator*. It tells FastAPI to run this function when a POST request arrives at that address. GET reads, POST does something, and PUT replaces something.
- **`claim_id: str`** matches `{claim_id}` in the address, so FastAPI fills it in from there.
- **`decision: Decision`** is a Pydantic model, so FastAPI reads it from the request's JSON body and checks it. If the check fails, your function never runs.
- **`with transaction() as db:`** opens the database. If anything inside raises an error, none of the changes are kept.
- **The `?` marks** pass values separately from the SQL. Never paste values into SQL text: that allows SQL injection.
- **`return`** gives back a dictionary, which FastAPI turns into JSON.

### Three kinds of refusal

| Code | Meaning | Example |
|---|---|---|
| 422 | The data has the wrong shape. Raised by Pydantic in `models.py` | Approving with a payout of 0 |
| 404 | No such thing. Raised by `find()` | `CLM-9 not found` |
| 409 | A valid request, but not allowed now. Raised by `move()`, `pay()` and the checks in `runs.py` | `CLM-1001 is not approved` |

### The most important function: `pay()`

Every payment goes through `pay()` in `claims.py`, whether the agent, a handler's sign-off or the clear-up asked for it. It refuses unless:

1. the claim is approved
2. it isn't already paid
3. the amount is exactly the approved payout
4. it is within $1,000, or a handler has signed it off

One function with all the checks means there is no side door.

### Python ideas to look for

| Idea | Where | What it does |
|---|---|---|
| Context manager | `transaction()` in `store.py` | Code before `yield` runs on entry, and code after it on exit |
| Type hints | Everywhere | `str \| None` means "text, or nothing" |
| Dictionary unpacking | `claim_view()` in `claims.py` | `{**a, "status": x}` copies `a` and adds to it |
| List comprehension | `seed()` in `store.py` | Builds a list in one expression |
| Validator | `Decision` in `models.py` | Checks two fields against each other |
| Whole cents | `cents()` in `claims.py` | Stores money as integers, because decimals such as 0.1 aren't exact in a computer |

`APIRouter` in `runs.py` is how FastAPI splits addresses across files. `main.py` joins it on with `app.include_router(router)`.

## 4. The agent: Python and LangChain

### What an agent is

A language model only produces text. An **agent** is a model in a loop, with tools:

```
   instructions + task
          |
          v
   +--> model replies ---- no tool call ----> finished
   |      |
   |      | "call read_policy"
   |      v
   |    our Python function runs
   |      |
   +------+ its result is added to the conversation
```

The model never runs code. It *asks* for a tool by name, our code runs it, and the model sees the result. LangChain's `create_agent` provides the loop. We supply the model, the tools and the instructions.

### Two agents

| | Queue agent | Claim agent |
|---|---|---|
| File | [queue_agent.py](../agent/queue_agent.py) | [claim_agent.py](../agent/claim_agent.py) |
| Job | Plan the run and hand out claims | Decide one claim |
| Instructions | [queue.md](../backend/instructions/queue.md) | [claim.md](../backend/instructions/claim.md) |
| Tools | `list_claims`, `write_todos`, `work_claim` | `read_claim`, `read_policy`, `read_claim_history`, `list_sections`, `read_section`, `decide_claim`, `pay_claim` |
| How many | One for each run | A new one for each attempt |

**The link between them is one line.** The queue agent's `work_claim` tool calls `claim_agent.run(...)`. So one agent is a tool of the other. It gets back only a line such as `CLM-1001: approve, $420.00, paid`.

Why two? A model rereads its whole conversation on every turn. With 25 claims in one conversation, each turn would cost more than the last, and details from one claim could leak into another. A fresh agent starts clean.

### How the files connect

```
__main__.py ------> queue_agent.py ------> claim_agent.py ------> api.py ----> backend
     |                    |                      |
     |                    +------> api.py        +------> model.py ----> OpenRouter
     |                    +------> model.py
     +------------> claim_agent.py   (when you name one claim)
     +------------> api.py           (to describe an error)
```

- [\_\_main\_\_.py](../agent/__main__.py) is what `uv run -m agent` runs. It reads your arguments and picks an agent.
- [api.py](../agent/api.py) has small helpers for calling the backend. `reply()` turns a 4xx answer into a `RefusedError`, which carries the backend's reason.
- [model.py](../agent/model.py) sets up the model. It uses OpenRouter, which accepts the same format as OpenAI. That's why the class is called `ChatOpenAI` while the model is DeepSeek.

There is no import from `agent/` to `backend/`. They are connected only by HTTP addresses, so each can change inside without breaking the other. (The agent's tests do import the backend, to run against the real rules.)

### What makes a tool

```python
@tool
def pay_claim(amount: float) -> str:
    """Pay the approved payout, in US dollars."""
    return submit(client, f"{path}/payment", {"amount": amount})
```

The model sees the function's name, its docstring and its argument types. **The docstring is part of the prompt**, so its wording matters.

This function sits inside `claim_tools(client, claim)` and remembers `path` from there, which is called a *closure*. `pay_claim` has no `claim_id` argument, so the model can't act on the wrong claim.

### The harness: what surrounds the model

The harness is ordinary code that keeps the agent on track when things go wrong.

| Problem | What the code does | Where |
|---|---|---|
| The backend refuses something | Returns the reason to the model as text, so it can correct itself | `submit()` in `claim_agent.py` |
| The agent crashes, or stops without deciding | Puts the claim back in the queue, or leaves it for a handler | `attempt()` and `settle()` |
| The agent approves but forgets to pay | Makes the payment due | `settle()` |
| The agent tries to work too many claims | Refuses past the cap | `refusal()` in `queue_agent.py` |
| The queue agent stops too early | Sends it back to work, at most twice | `completion_check()`, a *middleware* |
| The process was killed | The next queue run tidies up first | `clear_up()` in `runs.py` |
| The model loops forever | Stops it after a set number of steps | `recursion_limit` |

`attempt()` uses `try / except / finally`. The `finally` part runs whether the work succeeded or failed, which is how it settles the claim either way.

## 5. The dashboard: React and TypeScript

React builds the page from **components**: functions that return what to show. When the data changes, React runs the function again and updates the page.

### How the components fit together

```
index.html
  +-- main.tsx                     starts React
        +-- App.tsx                chooses the page from the address
              +-- Queue.tsx             #/
              |     +-- Run.tsx              the latest run and its to-do list
              +-- ClaimPage.tsx         #/claims/CLM-1001
              |     +-- SignOff.tsx          only when a sign-off is needed
              |     +-- Steps.tsx            what the agent read and did
              +-- Instructions.tsx      #/instructions
```

Three files are shared by the pages:

| File | Its one job |
|---|---|
| [api.ts](../dashboard/src/api.ts) | Every call to the backend, and the types of its replies |
| [parts.tsx](../dashboard/src/parts.tsx) | Reusable pieces: `Panel`, `Badge`, `Facts`, `Notice` |
| [format.ts](../dashboard/src/format.ts) | Turns raw values into text, such as `420` into `$420.00` |

[styles.css](../dashboard/src/styles.css) holds the look. A status such as `decided` is also a CSS class name, which is how it gets its color.

### The key idea: `usePolled`

Every page gets its data from this *hook* in `api.ts`. Here it is, simplified:

```tsx
export function usePolled<T>(path: Path<T>) {
  const [data, setData] = useState<T>();

  useEffect(() => {
    const read = () => { getJson(path).then(setData, ...) };
    read();
    const timer = setInterval(read, 2000);
    return () => clearInterval(timer);
  }, [path]);

  return { data, failed };
}
```

- **`useState`** is the component's memory. Calling `setData` stores a value *and* makes React draw the component again.
- **`useEffect`** runs code after drawing: here, it fetches at once and then every 2 seconds.
- **The returned function** is the cleanup. It stops the timer when you leave the page.
- **`[path]`** means "start again only if `path` changes".

So nothing "pushes" news to the browser. It asks every 2 seconds, which is called *polling*.

### Other React ideas to look for

| Idea | Where | What it does |
|---|---|---|
| Props | `<SignOff claimId={...} payout={...} />` in `ClaimPage.tsx` | Passes data from parent to child |
| Lists and `key` | `claims.map(...)` in `Queue.tsx` | Draws one row per claim. `key` tells React which is which |
| Conditional display | `{failed && <Notice failed />}` in `Queue.tsx` | Shows something only when it's true |
| Controlled input | The `<select>` in `SignOff.tsx` | React's state holds the chosen value |
| Page address | `App.tsx` | Watches the part of the address after `#`, so no routing library is needed |

### How the dashboard finds the backend

The dashboard asks for `/api/claims` with no server name, so the request goes to Vite on port 5173. The `proxy` line in [vite.config.ts](../dashboard/vite.config.ts) passes anything starting with `/api` to the backend on port 8000.

**Watch out:** the types in `api.ts` are written by hand to match the backend. If you rename a field in Python, TypeScript won't notice. You have to change both.

## 6. One claim, from start to finish

This joins everything together. You run `uv run -m agent CLM-1001` with the claim's page open.

| # | What happens | Where |
|---|---|---|
| 1 | Your argument is read, and the claim agent is chosen | `cli()` and `work()` in `agent/__main__.py` |
| 2 | The claim is started: `waiting` becomes `in_progress`, and attempts goes up by one | `attempt()` calls `start_claim` in `main.py` |
| 3 | The agent fetches its instructions from the backend and is created with its tools | `work()` in `claim_agent.py` |
| 4 | The model asks for `read_claim`. Our function fetches the claim and returns it | `claim_tools()` |
| 5 | Each message is saved as a step, as it happens | `steps()` and `add_step()` |
| 6 | Within 2 seconds the browser asks for the steps and shows the new one | `Steps.tsx` and `usePolled` |
| 7 | The model reads the policy, the history and the sections it needs | `read_section`, which uses `documents.py` |
| 8 | The model calls `decide_claim`. The backend checks and stores the decision | `Decision` in `models.py`, then `decide_claim` in `main.py` |
| 9 | **$1,000 or less:** the model calls `pay_claim`, and `pay()` checks it | `claims.py` |
| 10 | The code checks that nothing was left unfinished, and prints the report line | `settle()` and `report()` |

**Over $1,000**, step 8 sets the status to `waiting_for_sign_off` instead, and any attempt to pay gets a 409. The claim page then shows the sign-off panel. When a handler clicks the button, `SignOff.tsx` calls `signOff()` in `api.ts`, and `sign_off_claim` in `main.py` records the sign-off and pays, in one transaction.

**For the whole queue** (`uv run -m agent`), the queue agent wraps this. It creates a run, writes a to-do list, calls `work_claim` for each claim (steps 2 to 10 each time), then stores a summary.

## 7. The tests

| Tests | What they check |
|---|---|
| [backend/tests/](../backend/tests/) | The rules, by calling the API |
| [agent/tests/](../agent/tests/) | The agents, with a fake model that gives scripted replies |
| [App.test.tsx](../dashboard/src/App.test.tsx) | The pages, with a fake backend from [fixtures.ts](../dashboard/src/fixtures.ts) |
| [e2e/](../e2e/) | The real backend and dashboard together, in a real browser |

No test calls a real model, so they are free and give the same answer every time. Start with [test_claim_agent.py](../agent/tests/test_claim_agent.py) and [stubs.py](../agent/tests/stubs.py): a scripted conversation shows clearly what the agent loop does.

## 8. A reading order

1. [models.py](../backend/models.py): short, and it shows the vocabulary
2. [claims.py](../backend/claims.py): the rules
3. [main.py](../backend/main.py): the addresses that use them
4. [claim_agent.py](../agent/claim_agent.py), from the bottom up: `run`, `attempt`, `work`, then `claim_tools`
5. [queue_agent.py](../agent/queue_agent.py): the same ideas, one level up
6. [api.ts](../dashboard/src/api.ts), then [Queue.tsx](../dashboard/src/Queue.tsx), then [ClaimPage.tsx](../dashboard/src/ClaimPage.tsx)

## 9. Try it yourself

Start everything with `npm run dev`. None of these call the model except number 4.

1. **Explore the API.** Open `http://127.0.0.1:8000/docs`. FastAPI builds this page from the code. Try `list_claims`, then `get_claim` with `CLM-1001`.
2. **Get refused.** On the same page, try `pay_claim` on a claim that is still waiting. Find the line in `claims.py` that wrote the message you get back.
3. **Watch polling.** Open the dashboard, then your browser's developer tools and the Network tab. Which requests repeat every 2 seconds?
4. **Watch the agent.** Open a waiting claim's page, then run `uv run -m agent CLM-1002`, using that claim's id. This uses a little of your OpenRouter credit.
5. **Change a component.** Edit the `<h1>` in `Queue.tsx` and save. The page updates by itself. Undo it afterwards.
6. **Predict, then check.** What happens if the model approves $1,000.00 exactly? And $1,000.01? Find the comparison in `decide_claim`, then the test in [test_decisions.py](../backend/tests/test_decisions.py).

`npm run seed` puts all 25 claims back to waiting. It also erases every decision, payment and step.
