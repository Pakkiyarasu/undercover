import { paths, usePolled } from "./api";
import { Notice } from "./parts";

export function Instructions() {
  const { data, failed } = usePolled(paths.instructions);
  return (
    <>
      <h1>Agent instructions</h1>
      <p className="lead">
        What the UnderCover Agent is told before it works a claim. Read only.
      </p>
      {data ? (
        <section className="panel" aria-label="Instructions">
          <p className="prose">{data.text}</p>
        </section>
      ) : (
        <Notice failed={failed} />
      )}
    </>
  );
}
