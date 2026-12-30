import { paths, usePolled } from "./api";
import { Notice, Panel } from "./parts";

export function Instructions() {
  const { data, failed } = usePolled(paths.instructions);
  return (
    <>
      <h1>Agent instructions</h1>
      <p className="lead">
        What the UnderCover Agent is told before it starts work. Read only.
      </p>
      {data ? (
        <>
          <Panel title="For running the queue">
            <p className="prose">{data.queue}</p>
          </Panel>
          <Panel title="For working a claim">
            <p className="prose">{data.claim}</p>
          </Panel>
        </>
      ) : (
        <Notice failed={failed} />
      )}
    </>
  );
}
