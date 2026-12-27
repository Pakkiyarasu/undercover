import { useSyncExternalStore } from "react";
import { ClaimPage } from "./ClaimPage";
import { Instructions } from "./Instructions";
import { Queue } from "./Queue";

function subscribe(onChange: () => void) {
  addEventListener("hashchange", onChange);
  return () => {
    removeEventListener("hashchange", onChange);
  };
}

function Page({ hash }: Readonly<{ hash: string }>) {
  if (hash === "#/instructions") return <Instructions />;
  const claimId = /^#\/claims\/(CLM-\d+)$/.exec(hash)?.[1];
  return claimId ? <ClaimPage key={claimId} claimId={claimId} /> : <Queue />;
}

export function App() {
  const hash = useSyncExternalStore(subscribe, () => location.hash);
  const onInstructions = hash === "#/instructions";
  return (
    <>
      <header className="top">
        <a href="#/" className="brand">
          UnderCover
        </a>
        <span className="tagline">Travel insurance claims</span>
        <nav aria-label="Main">
          <a href="#/" aria-current={onInstructions ? undefined : "page"}>
            Queue
          </a>
          <a
            href="#/instructions"
            aria-current={onInstructions ? "page" : undefined}
          >
            Instructions
          </a>
        </nav>
      </header>
      <main>
        <Page hash={hash} />
      </main>
    </>
  );
}
