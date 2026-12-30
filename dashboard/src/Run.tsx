import { paths, type Run, usePolled } from "./api";
import { RUN_LABELS, time, TODO_LABELS } from "./format";
import { Badge, Panel } from "./parts";

const RUN_COLORS = {
  running: "in_progress",
  finished: "decided",
  stopped: "left_for_handler",
} as const;

const TODO_COLORS = {
  to_do: "waiting",
  in_progress: "in_progress",
  done: "decided",
  left_for_handler: "left_for_handler",
} as const;

function runTimes({ cap, started_at, finished_at }: Run) {
  const claims =
    cap === null ? "Every waiting claim" : `Capped at ${String(cap)}`;
  const ended = finished_at ? `, ended ${time(finished_at)}` : "";
  return `${claims}. Started ${time(started_at)}${ended}.`;
}

function Todos({ run }: Readonly<{ run: Run }>) {
  if (run.todos.length === 0)
    return (
      <p className="quiet">
        {run.status === "running"
          ? "The agent is planning its work."
          : "The agent wrote no to-do list."}
      </p>
    );
  return (
    <ol className="todos" aria-label="To-do list">
      {run.todos.map((todo, position) => (
        <li key={`${String(position)} ${todo.content}`}>
          <span>
            {todo.claim_id && (
              <a className="mono" href={`#/claims/${todo.claim_id}`}>
                {todo.claim_id}
              </a>
            )}{" "}
            {todo.content}
          </span>
          <Badge color={TODO_COLORS[todo.status]}>
            {TODO_LABELS[todo.status]}
          </Badge>
        </li>
      ))}
    </ol>
  );
}

export function LatestRun() {
  const { data: run } = usePolled(paths.latestRun);
  if (run === undefined) return null;
  return (
    <Panel title="Latest run">
      {run ? (
        <>
          <p className="run">
            <Badge color={RUN_COLORS[run.status]}>
              {RUN_LABELS[run.status]}
            </Badge>
            <span className="quiet">{runTimes(run)}</span>
          </p>
          {run.summary && <p className="prose">{run.summary}</p>}
          <Todos run={run} />
        </>
      ) : (
        <p className="quiet">
          No run yet. The agent&apos;s to-do list shows here once it starts on
          the queue.
        </p>
      )}
    </Panel>
  );
}
