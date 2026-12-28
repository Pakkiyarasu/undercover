import type { ReactNode } from "react";
import { type Claim, type Customer, paths, usePolled } from "./api";
import { date, DECISION_LABELS, label, money } from "./format";
import { Facts, Notice, Panel, StatusBadge } from "./parts";
import { SignOff } from "./SignOff";
import { Steps } from "./Steps";

function paymentText({ decision, payment, status }: Claim) {
  if (payment) return `Paid ${money(payment.amount)}`;
  if (status === "waiting_for_sign_off") return "Blocked until sign-off";
  return decision?.decision === "approve" ? "Not paid yet" : "None due";
}

function DecisionPanel({ claim }: Readonly<{ claim: Claim }>) {
  const { decision } = claim;
  const facts: [string, ReactNode][] = decision
    ? [
        ["Payout", <span className="mono">{money(decision.payout)}</span>],
        ["Payment", paymentText(claim)],
        ["Policy wording", `Section ${String(decision.policy_section)}`],
      ]
    : [];
  if (claim.sign_off) facts.push(["Signed off by", claim.sign_off.name]);
  return (
    <Panel title="Decision">
      {decision ? (
        <>
          <p className="headline">{DECISION_LABELS[decision.decision]}</p>
          <p>{decision.reason}</p>
          <Facts facts={facts} />
        </>
      ) : (
        <p className="quiet">No decision yet.</p>
      )}
    </Panel>
  );
}

function ItemsPanel({ claim }: Readonly<{ claim: Claim }>) {
  return (
    <Panel title="Items claimed">
      <table>
        <tbody>
          {claim.items.map((item) => (
            <tr key={item.description}>
              <td>
                {item.description}
                <small>{label(item.category)}</small>
              </td>
              <td className="amount mono">{money(item.amount)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <th>Total claimed</th>
            <td className="amount mono">{money(claim.amount_claimed)}</td>
          </tr>
        </tfoot>
      </table>
    </Panel>
  );
}

function PolicyPanel({ policyId }: Readonly<{ policyId: string }>) {
  const { data: policy, failed } = usePolled(paths.policy(policyId));
  return (
    <Panel title="Policy">
      {policy ? (
        <Facts
          facts={[
            ["Policy", <span className="mono">{policy.policy_id}</span>],
            ["Plan", policy.plan_limits.name],
            ["Add-ons", policy.add_ons.map(label).join(", ") || "None"],
            ["Bought", date(policy.purchased_on)],
            ["Destination", policy.trip.destination],
            [
              "Trip",
              `${date(policy.trip.departs_on)} to ${date(policy.trip.returns_on)}`,
            ],
            ["Trip cost", money(policy.trip.trip_cost)],
            ["Travelers", policy.travelers.join(", ")],
          ]}
        />
      ) : (
        <Notice failed={failed} />
      )}
    </Panel>
  );
}

function HistoryPanel({ customer }: Readonly<{ customer: Customer }>) {
  return (
    <Panel title="Claim history">
      {customer.previous_claims.length === 0 && (
        <p className="quiet">No earlier claims.</p>
      )}
      <ul className="history">
        {customer.previous_claims.map((earlier) => (
          <li key={earlier.claim_id}>
            {earlier.summary}
            <small>
              <span className="mono">{earlier.claim_id}</span>,{" "}
              {date(earlier.filed_on)}, {earlier.outcome},{" "}
              {money(earlier.amount_paid)}
            </small>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function ClaimDetail({ claim }: Readonly<{ claim: Claim }>) {
  const { data: customer } = usePolled(paths.customer(claim.customer_id));
  return (
    <>
      <a href="#/">Back to the queue</a>
      <div className="title">
        <h1>
          <span className="mono">{claim.claim_id}</span> {customer?.name}
        </h1>
        <StatusBadge status={claim.status} />
      </div>
      <p className="lead">{claim.summary}</p>
      <div className="columns">
        <div>
          {claim.status === "waiting_for_sign_off" && claim.decision && (
            <SignOff claimId={claim.claim_id} payout={claim.decision.payout} />
          )}
          <DecisionPanel claim={claim} />
          <Panel title="Customer's story">
            <p>{claim.story}</p>
            <Facts
              facts={[
                ["Type", label(claim.claim_type)],
                ["Incident", date(claim.incident_date)],
                ["Location", claim.incident_location],
                ["Submitted", date(claim.submitted_on)],
              ]}
            />
          </Panel>
          <ItemsPanel claim={claim} />
          <Panel title="Documents">
            {claim.documents.length === 0 && (
              <p className="quiet">No documents.</p>
            )}
            {claim.documents.map((document) => (
              <article key={document.name}>
                <h3>{document.name}</h3>
                <p>{document.content}</p>
              </article>
            ))}
          </Panel>
        </div>
        <div>
          <Steps claimId={claim.claim_id} />
          <PolicyPanel policyId={claim.policy_id} />
          {customer && <HistoryPanel customer={customer} />}
        </div>
      </div>
    </>
  );
}

export function ClaimPage({ claimId }: Readonly<{ claimId: string }>) {
  const { data: claim, failed } = usePolled(paths.claim(claimId));
  return claim ? <ClaimDetail claim={claim} /> : <Notice failed={failed} />;
}
