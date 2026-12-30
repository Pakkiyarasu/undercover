import { useEffect, useState } from "react";

export type Status =
  | "waiting"
  | "in_progress"
  | "waiting_for_sign_off"
  | "decided"
  | "left_for_handler";

export interface QueuedClaim {
  claim_id: string;
  customer_name: string;
  claim_type: string;
  summary: string;
  submitted_on: string;
  amount_claimed: number;
  status: Status;
}

export interface Claim {
  claim_id: string;
  policy_id: string;
  customer_id: string;
  claim_type: string;
  submitted_on: string;
  incident_date: string;
  incident_location: string;
  summary: string;
  story: string;
  items: { description: string; category: string; amount: number }[];
  amount_claimed: number;
  documents: { name: string; type: string; content: string }[];
  status: Status;
  decision: {
    decision: "approve" | "decline" | "refer";
    payout: number;
    reason: string;
    policy_section: number;
    decided_at: string;
  } | null;
  sign_off: { handler_id: string; name: string; signed_off_at: string } | null;
  payment: { amount: number; paid_at: string } | null;
}

export interface Policy {
  policy_id: string;
  plan_limits: { name: string };
  add_ons: string[];
  purchased_on: string;
  trip: {
    destination: string;
    departs_on: string;
    returns_on: string;
    trip_cost: number;
  };
  travelers: string[];
}

export interface Customer {
  name: string;
  customer_since: string;
  previous_claims: {
    claim_id: string;
    filed_on: string;
    summary: string;
    outcome: string;
    amount_paid: number;
  }[];
}

export interface Handler {
  handler_id: string;
  name: string;
}

export interface Step {
  step_id: number;
  kind: "message" | "tool_call" | "tool_result" | "reading" | "stopped";
  title: string;
  content: string;
  created_at: string;
}

export interface Run {
  run_id: number;
  status: "running" | "finished" | "stopped";
  cap: number | null;
  summary: string | null;
  started_at: string;
  finished_at: string | null;
  todos: {
    content: string;
    claim_id: string | null;
    status: "to_do" | "in_progress" | "done" | "left_for_handler";
  }[];
}

/** A backend path that carries the type of its reply. */
type Path<T> = string & { readonly reply?: T };

export const paths = {
  claims: "/api/claims" as Path<QueuedClaim[]>,
  claim: (id: string): Path<Claim> => `/api/claims/${id}`,
  steps: (id: string): Path<Step[]> => `/api/claims/${id}/steps`,
  policy: (id: string): Path<Policy> => `/api/policies/${id}`,
  customer: (id: string): Path<Customer> => `/api/customers/${id}`,
  latestRun: "/api/runs/latest" as Path<Run | null>,
  handlers: "/api/handlers" as Path<Handler[]>,
  instructions: "/api/instructions" as Path<{ queue: string; claim: string }>,
};

const POLL_MS = 2000;

async function getJson(path: string): Promise<unknown> {
  const response = await fetch(path);
  if (!response.ok) throw new Error(response.statusText);
  return response.json();
}

export async function signOff(claimId: string, handlerId: string) {
  const response = await fetch(`/api/claims/${claimId}/sign-off`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ handler_id: handlerId }),
  });
  if (!response.ok) throw new Error(response.statusText);
}

/** Reads a path now and every two seconds. */
export function usePolled<T>(path: Path<T>) {
  const [data, setData] = useState<T>();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let current = true;
    const read = () => {
      getJson(path).then(
        (result) => {
          if (!current) return;
          setData(result as T);
          setFailed(false);
        },
        () => {
          if (current) setFailed(true);
        },
      );
    };
    read();
    const timer = setInterval(read, POLL_MS);
    return () => {
      current = false;
      clearInterval(timer);
    };
  }, [path]);

  return { data, failed };
}
