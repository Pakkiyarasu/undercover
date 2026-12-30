import { paths, type Status, usePolled } from "./api";
import { date, label, money, STATUS_LABELS } from "./format";
import { Notice, StatusBadge } from "./parts";
import { LatestRun } from "./Run";

const STATUSES = Object.keys(STATUS_LABELS) as Status[];

export function Queue() {
  const { data: claims, failed } = usePolled(paths.claims);
  if (!claims) return <Notice failed={failed} />;

  return (
    <>
      <h1>Claims queue</h1>
      {failed && <Notice failed />}
      <ul className="counts">
        {STATUSES.map((status) => (
          <li key={status} className={`count ${status}`}>
            <strong>
              {claims.filter((claim) => claim.status === status).length}
            </strong>
            <span>{STATUS_LABELS[status]}</span>
          </li>
        ))}
      </ul>
      <LatestRun />
      <section className="panel" aria-label="Claims">
        <table className="queue">
          <thead>
            <tr>
              <th>Claim</th>
              <th>Customer</th>
              <th className="wide">Type</th>
              <th className="wide">Submitted</th>
              <th className="amount">Claimed</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {claims.map((claim) => (
              <tr key={claim.claim_id}>
                <td>
                  <a className="mono" href={`#/claims/${claim.claim_id}`}>
                    {claim.claim_id}
                  </a>
                </td>
                <td>
                  {claim.customer_name}
                  <small className="wide">{claim.summary}</small>
                </td>
                <td className="wide">{label(claim.claim_type)}</td>
                <td className="wide">{date(claim.submitted_on)}</td>
                <td className="amount mono">{money(claim.amount_claimed)}</td>
                <td>
                  <StatusBadge status={claim.status} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </>
  );
}
