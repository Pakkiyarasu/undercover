import type { ReactNode } from "react";
import type { Status } from "./api";
import { STATUS_LABELS } from "./format";

/** A label in the color of a claim's status. */
export function Badge({
  color,
  children,
}: Readonly<{ color: Status; children: ReactNode }>) {
  return <span className={`badge ${color}`}>{children}</span>;
}

export function StatusBadge({ status }: Readonly<{ status: Status }>) {
  return <Badge color={status}>{STATUS_LABELS[status]}</Badge>;
}

export function Panel({
  title,
  children,
}: Readonly<{
  title: string;
  children: ReactNode;
}>) {
  return (
    <section className="panel" aria-label={title}>
      <h2>{title}</h2>
      {children}
    </section>
  );
}

export function Facts({ facts }: Readonly<{ facts: [string, ReactNode][] }>) {
  return (
    <dl className="facts">
      {facts.map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Notice({ failed }: Readonly<{ failed: boolean }>) {
  return (
    <p role="status" className={failed ? "alert" : "quiet"}>
      {failed ? "The backend is not answering. Trying again." : "Loading"}
    </p>
  );
}
