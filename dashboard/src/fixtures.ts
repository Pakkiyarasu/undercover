import { vi } from "vitest";
import type { Claim, Customer, Policy, QueuedClaim, Run, Step } from "./api";

export const queued: QueuedClaim = {
  claim_id: "CLM-1001",
  customer_name: "Maya Patel",
  claim_type: "trip_delay",
  summary: "Flight home canceled",
  submitted_on: "2026-06-24",
  amount_claimed: 1420,
  status: "waiting",
};

export const claim: Claim = {
  claim_id: "CLM-1001",
  policy_id: "POL-2001",
  customer_id: "CUS-3001",
  claim_type: "trip_delay",
  submitted_on: "2026-06-24",
  incident_date: "2026-06-18",
  incident_location: "Rome, Italy",
  summary: "Flight home canceled",
  story: "My flight was canceled.",
  items: [
    { description: "Airport hotel", category: "accommodation", amount: 1420 },
  ],
  amount_claimed: 1420,
  documents: [
    { name: "Hotel receipt", type: "receipt", content: "Total paid." },
  ],
  status: "waiting",
  decision: null,
  sign_off: null,
  payment: null,
};

export const decision: Claim["decision"] = {
  decision: "approve",
  payout: 420,
  reason: "The delay is covered.",
  policy_section: 3,
  decided_at: "2026-07-01T10:00:00+00:00",
};

export const policy: Policy = {
  policy_id: "POL-2001",
  plan_limits: { name: "UnderCover Premium" },
  add_ons: [],
  purchased_on: "2026-04-22",
  trip: {
    destination: "Rome, Italy",
    departs_on: "2026-06-10",
    returns_on: "2026-06-18",
    trip_cost: 3100,
  },
  travelers: ["Maya Patel"],
};

export const customer: Customer = {
  name: "Maya Patel",
  customer_since: "2023-04-11",
  previous_claims: [
    {
      claim_id: "CLM-0412",
      filed_on: "2024-08-19",
      summary: "Checked bag arrived late",
      outcome: "approved",
      amount_paid: 140,
    },
  ],
};

export const step: Step = {
  step_id: 1,
  kind: "tool_call",
  title: "read_claim",
  content: "{}",
  created_at: "2026-07-01T10:00:00+00:00",
};

export const run: Run = {
  run_id: 1,
  status: "running",
  cap: 5,
  summary: null,
  started_at: "2026-07-01T10:00:00+00:00",
  finished_at: null,
  todos: [],
};

/** Answers each path with the reply it has now, so a test can change it. */
export function stubBackend(replies: Record<string, unknown>) {
  const fetch = vi.fn((path: string) =>
    Promise.resolve(
      path in replies
        ? Response.json(replies[path])
        : new Response("{}", { status: 404 }),
    ),
  );
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

export const claimReplies = (): Record<string, unknown> => ({
  "/api/claims/CLM-1001": claim,
  "/api/claims/CLM-1001/steps": [],
  "/api/policies/POL-2001": policy,
  "/api/customers/CUS-3001": customer,
  "/api/handlers": [
    { handler_id: "HND-01", name: "Dana Whitfield" },
    { handler_id: "HND-02", name: "Marcus Oyelaran" },
  ],
});
