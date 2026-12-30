import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "./App";
import {
  claim,
  claimReplies,
  decision,
  queued,
  run,
  step,
  stubBackend,
} from "./fixtures";

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  location.hash = "";
});

const poll = () => act(() => vi.advanceTimersByTimeAsync(2000));

it("shows the queue with a count for each status", async () => {
  stubBackend({
    "/api/claims": [
      queued,
      { ...queued, claim_id: "CLM-1002", status: "decided" },
      { ...queued, claim_id: "CLM-1003", status: "decided" },
    ],
  });
  render(<App />);
  const row = await screen.findByRole("row", { name: /CLM-1001/ });
  expect(within(row).getByText("Maya Patel")).toBeDefined();
  expect(within(row).getByText("Trip delay")).toBeDefined();
  expect(within(row).getByText("$1,420.00")).toBeDefined();
  expect(within(row).getByText("Waiting")).toBeDefined();
  expect(
    screen.getAllByRole("listitem").map((item) => item.textContent),
  ).toEqual([
    "1Waiting",
    "0In progress",
    "0Waiting for sign-off",
    "2Decided",
    "0Left for a handler",
  ]);
});

it("follows a run and its to-do list without a reload", async () => {
  const replies: Record<string, unknown> = {
    "/api/claims": [queued],
    "/api/runs/latest": null,
  };
  stubBackend(replies);
  render(<App />);
  expect(await screen.findByText(/No run yet/)).toBeDefined();

  replies["/api/runs/latest"] = run;
  await poll();
  expect(screen.getByText("Running")).toBeDefined();
  expect(screen.getByText(/^Capped at 5. Started/)).toBeDefined();
  expect(screen.getByText("The agent is planning its work.")).toBeDefined();

  const todo = { content: "Delay", claim_id: "CLM-1001", status: "done" };
  replies["/api/runs/latest"] = {
    ...run,
    status: "finished",
    cap: null,
    summary: "Two claims worked.",
    finished_at: run.started_at,
    todos: [
      todo,
      { ...todo, claim_id: "CLM-1002", status: "left_for_handler" },
      { ...todo, claim_id: "CLM-1003", status: "in_progress" },
      { ...todo, claim_id: null, status: "to_do" },
    ],
  };
  await poll();
  const list = screen.getByRole("list", { name: "To-do list" });
  expect(
    within(list)
      .getAllByRole("listitem")
      .map((item) => item.textContent),
  ).toEqual([
    "CLM-1001 DelayDone",
    "CLM-1002 DelayLeft for a handler",
    "CLM-1003 DelayIn progress",
    " DelayTo do",
  ]);
  expect(
    within(list).getByRole("link", { name: "CLM-1001" }).getAttribute("href"),
  ).toBe("#/claims/CLM-1001");
  expect(screen.getByText("Two claims worked.")).toBeDefined();
  expect(
    screen.getByText(/^Every waiting claim. Started.*ended/),
  ).toBeDefined();
});

it("shows a run that stopped before it had a list", async () => {
  stubBackend({
    "/api/claims": [queued],
    "/api/runs/latest": { ...run, status: "stopped", summary: "It stopped." },
  });
  render(<App />);
  expect(await screen.findByText("Stopped")).toBeDefined();
  expect(screen.getByText("The agent wrote no to-do list.")).toBeDefined();
});

it("shows what the agent read once, and an attempt that failed", async () => {
  location.hash = "#/claims/CLM-1001";
  const title = "Claims manual, section 9: Repeat claims";
  const reading = { ...step, kind: "reading", title, content: "Third claim." };
  stubBackend({
    ...claimReplies(),
    "/api/claims/CLM-1001/steps": [
      reading,
      { ...reading, step_id: 2 },
      {
        ...step,
        step_id: 3,
        kind: "stopped",
        title: "Attempt 1 failed",
        content: "The model timed out.",
      },
    ],
  });
  render(<App />);
  const panel = await screen.findByRole("region", {
    name: "What the agent read",
  });
  expect(await within(panel).findAllByText(title)).toHaveLength(1);
  expect(screen.getByText("Attempt 1 failed")).toBeDefined();
  expect(screen.getByText("The model timed out.")).toBeDefined();
});

it("says when the backend is down and recovers", async () => {
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  render(<App />);
  expect(await screen.findByText(/not answering/)).toBeDefined();
  stubBackend({ "/api/claims": [queued] });
  await poll();
  expect(screen.getByText("Maya Patel")).toBeDefined();
  expect(screen.queryByText(/not answering/)).toBeNull();
});

it("shows a claim in full", async () => {
  location.hash = "#/claims/CLM-1001";
  stubBackend(claimReplies());
  render(<App />);
  for (const text of [
    "My flight was canceled.",
    "Airport hotel",
    "Total paid.",
    "UnderCover Premium",
    "Checked bag arrived late",
    "No decision yet.",
    "The agent has not worked on this claim yet.",
  ])
    expect(await screen.findByText(text)).toBeDefined();
});

it("follows the agent's work without a reload", async () => {
  location.hash = "#/claims/CLM-1001";
  const replies = claimReplies();
  stubBackend(replies);
  render(<App />);
  await screen.findByText("No decision yet.");

  replies["/api/claims/CLM-1001/steps"] = [
    step,
    { ...step, step_id: 2, kind: "tool_result", content: "The story" },
    { ...step, step_id: 3, kind: "message", title: "Agent", content: "Done." },
  ];
  replies["/api/claims/CLM-1001"] = {
    ...claim,
    status: "decided",
    decision,
    payment: { amount: 420, paid_at: decision?.decided_at },
  };
  await poll();
  expect(screen.getByText("Read claim")).toBeDefined();
  expect(screen.getByText("Read claim: done")).toBeDefined();
  expect(screen.getByText("Done.")).toBeDefined();
  expect(screen.getByText("Approved")).toBeDefined();
  expect(screen.getByText("The delay is covered.")).toBeDefined();
  expect(screen.getByText("Section 3")).toBeDefined();
  expect(screen.getByText("Paid $420.00")).toBeDefined();
});

it.each([
  ["approve", "decided", "Not paid yet"],
  ["refer", "decided", "None due"],
  ["approve", "waiting_for_sign_off", "Blocked until sign-off"],
])("says where the payment stands: %s, %s", async (choice, status, text) => {
  location.hash = "#/claims/CLM-1001";
  stubBackend({
    ...claimReplies(),
    "/api/claims/CLM-1001": {
      ...claim,
      status,
      decision: { ...decision, decision: choice },
    },
  });
  render(<App />);
  expect(await screen.findByText(text)).toBeDefined();
});

const waitingForSignOff = () => ({
  ...claimReplies(),
  "/api/claims/CLM-1001": {
    ...claim,
    status: "waiting_for_sign_off",
    decision: { ...decision, payout: 2000 },
  },
});

async function chooseDana() {
  const button = await screen.findByRole("button", { name: /Sign off/ });
  expect(button).toHaveProperty("disabled", true);
  await screen.findByRole("option", { name: "Dana Whitfield" });
  fireEvent.change(screen.getByLabelText("Handler"), {
    target: { value: "HND-01" },
  });
  return button;
}

it("signs off a payout over the limit", async () => {
  location.hash = "#/claims/CLM-1001";
  const replies: Record<string, unknown> = {
    ...waitingForSignOff(),
    "/api/claims/CLM-1001/sign-off": {},
  };
  const fetch = stubBackend(replies);
  render(<App />);
  const button = await chooseDana();
  expect(button.textContent).toBe("Sign off and pay $2,000.00");
  fireEvent.click(button);
  expect(fetch).toHaveBeenCalledWith(
    "/api/claims/CLM-1001/sign-off",
    expect.objectContaining({ body: '{"handler_id":"HND-01"}' }),
  );

  replies["/api/claims/CLM-1001"] = {
    ...claim,
    status: "decided",
    decision: { ...decision, payout: 2000 },
    sign_off: { handler_id: "HND-01", name: "Dana Whitfield" },
    payment: { amount: 2000 },
  };
  await poll();
  expect(screen.getByText("Dana Whitfield")).toBeDefined();
  expect(screen.getByText("Paid $2,000.00")).toBeDefined();
  expect(screen.queryByRole("button")).toBeNull();
});

it("says when a sign-off fails", async () => {
  location.hash = "#/claims/CLM-1001";
  stubBackend(waitingForSignOff());
  render(<App />);
  fireEvent.click(await chooseDana());
  expect(await screen.findByText(/did not go through/)).toBeDefined();
});

it("shows the instructions with no way to edit them", async () => {
  location.hash = "#/instructions";
  stubBackend({
    "/api/instructions": {
      queue: "Work every claim.",
      claim: "Work one claim at a time.",
    },
  });
  render(<App />);
  expect(await screen.findByText("Work every claim.")).toBeDefined();
  expect(screen.getByText("Work one claim at a time.")).toBeDefined();
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
});
