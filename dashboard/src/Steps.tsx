import { paths, type Step, usePolled } from "./api";
import { label, time } from "./format";
import { Panel } from "./parts";

function StepContent({ step }: Readonly<{ step: Step }>) {
  if (step.kind === "message" || step.kind === "stopped")
    return <p className="prose">{step.content}</p>;
  if (step.content === "{}") return null;
  return (
    <details>
      <summary>{step.kind === "tool_call" ? "Details" : "Result"}</summary>
      <pre>{step.content}</pre>
    </details>
  );
}

export function Steps({ claimId }: Readonly<{ claimId: string }>) {
  const { data: steps = [] } = usePolled(paths.steps(claimId));
  return (
    <Panel title="Agent activity">
      {steps.length === 0 && (
        <p className="quiet">The agent has not worked on this claim yet.</p>
      )}
      <ol className="steps" aria-live="polite">
        {steps.map((step) => (
          <li key={step.step_id} className={step.kind}>
            <header>
              <span>
                {label(step.title)}
                {step.kind === "tool_result" && ": done"}
              </span>
              <time className="mono">{time(step.created_at)}</time>
            </header>
            <StepContent step={step} />
          </li>
        ))}
      </ol>
    </Panel>
  );
}
