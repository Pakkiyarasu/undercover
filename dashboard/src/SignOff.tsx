import { useState } from "react";
import { paths, signOff, usePolled } from "./api";
import { money } from "./format";
import { Panel } from "./parts";

export function SignOff({
  claimId,
  payout,
}: Readonly<{ claimId: string; payout: number }>) {
  const { data: handlers = [] } = usePolled(paths.handlers);
  const [handlerId, setHandlerId] = useState("");
  const [state, setState] = useState<"ready" | "sending" | "failed">("ready");

  const submit = () => {
    setState("sending");
    signOff(claimId, handlerId).catch(() => {
      setState("failed");
    });
  };

  return (
    <Panel title="Sign-off needed">
      <p>
        The agent approved {money(payout)}. The payment is blocked until a
        handler signs it off.
      </p>
      <div className="sign-off">
        <label>
          Handler
          <select
            value={handlerId}
            onChange={(event) => {
              setHandlerId(event.target.value);
            }}
          >
            <option value="">Choose your name</option>
            {handlers.map((handler) => (
              <option key={handler.handler_id} value={handler.handler_id}>
                {handler.name}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          disabled={!handlerId || state === "sending"}
          onClick={submit}
        >
          Sign off and pay {money(payout)}
        </button>
      </div>
      {state === "failed" && (
        <p role="alert" className="alert">
          The sign-off did not go through. Try again.
        </p>
      )}
    </Panel>
  );
}
