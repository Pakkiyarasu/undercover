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
  ).toEqual(["1Waiting", "0In progress", "0Waiting for sign-off", "2Decided"]);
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
