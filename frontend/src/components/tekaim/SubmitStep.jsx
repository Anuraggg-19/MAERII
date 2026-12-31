import React, { useEffect, useState } from "react";
import { tekaimRequest } from "../../services/api";
import { ErrorBox, Loading } from "../common";
import { Changes } from "./Corrections";
import { FormError, useSubmit } from "./fields";

export function CheckList({ checks, onOpen }) {
  return (
    <ul className="tk-checks">
      {checks.map((c, i) => (
        <li key={i} className={c.level}>
          <strong>{c.level === "problem" ? "Needs fixing: " : "Note: "}</strong>
          {c.text}{" "}
          {onOpen && (
            <button
              type="button"
              className="plain-button"
              onClick={() => onOpen(c.section)}
            >
              Go to section
            </button>
          )}
        </li>
      ))}
    </ul>
  );
}

export default function SubmitStep({
  contribution,
  save,
  revision,
  openSection,
  done,
  own,
}) {
  const [checks, setChecks] = useState(null);
  const [changes, setChanges] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const { busy, error, submit } = useSubmit();
  const url = "contributions/" + contribution.contribution_id;
  async function load() {
    setLoadError("");
    try {
      // The checks read the saved answers, so save the latest ones first.
      if (!(await save()))
        throw new Error("Your latest answers are not saved.");
      const result = await tekaimRequest(url + "/checks");
      setChanges(result.changes);
      setChecks(result.checks);
    } catch (e) {
      setLoadError(e.message);
    }
  }
  useEffect(() => {
    load();
  }, []);
  if (loadError) return <ErrorBox message={loadError} retry={load} />;
  if (!checks) return <Loading>Checking the answers…</Loading>;
  const unchanged = changes?.length === 0;
  const blocked = unchanged || checks.some((c) => c.level === "problem");
  return (
    <>
      <p>
        {unchanged
          ? "Change what needs correcting before submitting."
          : blocked
            ? "Please fix these points before submitting."
            : checks.length
              ? "Ready to submit. The notes below are only suggestions."
              : "Ready to submit."}
      </p>
      <CheckList checks={checks} onOpen={openSection} />
      {changes && (
        <>
          <h4>What changes</h4>
          <Changes changes={changes} />
        </>
      )}
      <p className="tk-hint">
        After you submit, the answers are locked and a reviewer reads them. The
        reviewer can approve them, return them for changes, or reject them.
      </p>
      <label className="tk-choice tk-agree">
        <input
          type="checkbox"
          checked={confirmed}
          onChange={(e) => setConfirmed(e.target.checked)}
        />
        <span>
          {own
            ? "I have checked these answers and agree with them."
            : "I read the answers back to the contributor, and they agree with them."}
        </span>
      </label>
      <FormError>{error}</FormError>
      <button
        type="button"
        className="market-trigger"
        disabled={busy || blocked || !confirmed}
        onClick={() =>
          submit(async () => {
            await tekaimRequest(url + "/submit", {
              body: { revision: revision(), confirmed },
            });
            done();
          })
        }
      >
        {busy ? "Submitting…" : "Submit for review"}
      </button>
    </>
  );
}
