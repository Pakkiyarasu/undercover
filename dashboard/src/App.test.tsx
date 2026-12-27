import { act, cleanup, render, screen, within } from "@testing-library/react";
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

it("shows the instructions with no way to edit them", async () => {
  location.hash = "#/instructions";
  stubBackend({ "/api/instructions": { text: "Work one claim at a time." } });
  render(<App />);
  expect(await screen.findByText("Work one claim at a time.")).toBeDefined();
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.queryByRole("button")).toBeNull();
});
