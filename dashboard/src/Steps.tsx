import { paths, type Step, usePolled } from "./api";
import { label, time } from "./format";
import { Panel } from "./parts";

const SUMMARIES = {
  tool_call: "Details",
  tool_result: "Result",
  reading: "Read the section",
};

function StepContent({ step }: Readonly<{ step: Step }>) {
  if (step.kind === "message" || step.kind === "stopped")
    return <p className="prose">{step.content}</p>;
  if (step.content === "{}") return null;
  return (
    <details>
      <summary>{SUMMARIES[step.kind]}</summary>
      <pre>{step.content}</pre>
    </details>
  );
}

function Readings({ steps }: Readonly<{ steps: Step[] }>) {
  const read = steps.filter((step) => step.kind === "reading");
  const titles = [...new Set(read.map((step) => step.title))];
  return (
    <Panel title="What the agent read">
      {titles.length === 0 && (
        <p className="quiet">No sections of the wording or the manual yet.</p>
      )}
      <ul className="readings">
        {titles.map((title) => (
          <li key={title}>{title}</li>
        ))}
      </ul>
    </Panel>
  );
}

export function Steps({ claimId }: Readonly<{ claimId: string }>) {
  const { data: steps = [] } = usePolled(paths.steps(claimId));
  return (
    <>
      <Readings steps={steps} />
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
    </>
  );
}
