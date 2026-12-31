import React, { useEffect, useId, useState } from "react";
import { tekaimRequest } from "../../services/api";
import { Empty, ErrorBox, Loading } from "../common";
import { Choices, Field, FormError, useSubmit } from "./fields";

const ABOUT_STATEMENT = {
  interpretation: "It does not answer this question, or is misleading here",
  attribution: "It is credited to the wrong source",
  outdated: "It is wrong or out of date",
  privacy: "It reveals something private",
};
const ABOUT_TOPIC = {
  missing: "Something important is missing",
  experience: "My experience is different",
};
const KINDS = { ...ABOUT_STATEMENT, ...ABOUT_TOPIC };
const STATUS = {
  open: "New",
  in_review: "Being checked",
  resolved: "Action taken",
  dismissed: "No change needed",
};
const OUTCOMES = {
  excluded: "Stop using this statement for this topic",
  correction: "Ask the contributor for a correction",
  held: "Stop using the whole account while it is checked",
  new_account: "New knowledge needs to be collected",
};
const SOURCE = {
  current: "The account is in use.",
  updated: "The account has since been replaced by a newer version.",
  on_hold: "The account is on hold and not used in answers.",
  unavailable: "The account is no longer available.",
};
const ACTIONS = {
  report: "Reported",
  start: "Check started",
  resolve: "Action taken",
  dismiss: "No change needed",
  reopen: "Opened again",
  identify: "Statement identified",
};

// Opened from an answer. `target` is missing when the report is about a whole topic.
export function ReportButton({ mfpId, topic, target, chosenByAi, subject }) {
  const id = useId(); // two statements can share a label, but never a form
  const [state, setState] = useState("closed");
  const [kind, setKind] = useState("");
  const [comment, setComment] = useState("");
  const { busy, error, setError, submit } = useSubmit();
  if (state === "sent")
    return (
      <p className="tk-hint" role="status">
        Thank you. A reviewer will check this.
        {kind === "privacy" &&
          " Until then, it is not used in new answers."}{" "}
        You can follow it under Expert Knowledge, Feedback.
      </p>
    );
  if (state === "closed")
    return (
      <button
        type="button"
        className="plain-button tk-report"
        disabled={busy}
        aria-label={
          target
            ? `Report this statement: ${subject}`
            : `Add or report something about ${subject}`
        }
        onClick={() =>
          submit(async () => {
            try {
              await tekaimRequest("me");
              setState("open");
            } catch (e) {
              if (e.status !== 401) throw e;
              setState("login");
            }
          })
        }
      >
        {target ? "Report this" : "Something missing or different?"}
      </button>
    );
  if (state === "login")
    return (
      <p className="tk-hint" role="status">
        Please <a href="#experts">log in to Expert Knowledge</a> first, so a
        reviewer’s answer can reach you. Then ask again and report it here.
      </p>
    );
  return (
    <form
      className="tk-group"
      onSubmit={(e) => {
        e.preventDefault();
        if (!kind) return setError("Choose what this is about.");
        submit(async () => {
          await tekaimRequest("feedback", {
            body: {
              mfp_id: mfpId,
              topic,
              kind,
              comment,
              target,
              chosen_by_ai: chosenByAi,
            },
          });
          setState("sent");
        });
      }}
    >
      <Choices
        legend={target ? "What is wrong?" : "What would you like to say?"}
        name={"kind-" + id}
        options={target ? ABOUT_STATEMENT : ABOUT_TOPIC}
        value={kind}
        onChange={setKind}
      />
      <Field
        label="Explain briefly"
        hint="A reviewer reads this. Leave out names and contact details."
      >
        <textarea
          rows="2"
          required
          minLength="5"
          maxLength="1000"
          value={comment}
          onChange={(e) => setComment(e.target.value)}
        />
      </Field>
      <FormError>{error}</FormError>
      <div className="tk-actions">
        <button className="plain-button" disabled={busy}>
          {busy ? "Sending…" : "Send report"}
        </button>
        <button
          type="button"
          className="plain-button"
          onClick={() => setState("closed")}
        >
          Cancel
        </button>
      </div>
    </form>
  );
}

function Decide({ item, update }) {
  const [outcome, setOutcome] = useState("");
  const [note, setNote] = useState("");
  const { busy, error, setError, submit } = useSubmit();
  function send(action) {
    if (action === "resolve" && !outcome)
      return setError("Choose what to do about this report.");
    if (action !== "start" && !note.trim())
      return setError("Write a short explanation for the reporter.");
    submit(async () => {
      const body = {
        action,
        note,
        outcome: action === "resolve" ? outcome : null,
      };
      update(
        (await tekaimRequest(`feedback/${item.feedback_id}/decision`, { body }))
          .feedback,
      );
    });
  }
  if (item.status === "open")
    return (
      <>
        <button
          className="market-trigger"
          disabled={busy}
          onClick={() => send("start")}
        >
          Start checking
        </button>
        <FormError>{error}</FormError>
      </>
    );
  const checking = item.status === "in_review";
  return (
    <>
      {checking && (
        <Choices
          legend="If something should be done, choose what"
          name={"outcome-" + item.feedback_id}
          options={Object.fromEntries(
            item.outcomes.map((key) => [key, OUTCOMES[key]]),
          )}
          value={outcome}
          onChange={setOutcome}
        />
      )}
      <Field
        label={checking ? "Explanation" : "Why open it again?"}
        hint={
          outcome === "correction" || outcome === "held"
            ? "The reporter and the contributor both see this."
            : "The reporter sees this."
        }
      >
        <textarea
          rows="2"
          maxLength="1000"
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      </Field>
      <FormError>{error}</FormError>
      <div className="tk-actions">
        {checking ? (
          <>
            <button
              className="market-trigger"
              disabled={busy}
              onClick={() => send("resolve")}
            >
              Take this action
            </button>
            <button
              className="plain-button"
              disabled={busy}
              onClick={() => send("dismiss")}
            >
              No change needed
            </button>
          </>
        ) : (
          <button
            className="plain-button"
            disabled={busy}
            onClick={() => send("reopen")}
          >
            Open again
          </button>
        )}
      </div>
    </>
  );
}

// Old reports name only the question. Until someone says which answer is meant,
// every answer to that question stays out of use.
function Identify({ item, update }) {
  const [passage, setPassage] = useState("");
  const { busy, error, setError, submit } = useSubmit();
  return (
    <form
      className="tk-group"
      onSubmit={(e) => {
        e.preventDefault();
        if (!passage) return setError("Choose one statement.");
        submit(async () => {
          const body = { action: "identify", passage_id: passage };
          update(
            (
              await tekaimRequest(`feedback/${item.feedback_id}/decision`, {
                body,
              })
            ).feedback,
          );
        });
      }}
    >
      {item.status === "resolved" && item.outcome === "excluded" && (
        <p className="tk-hint">
          This older report does not say which statement it is about, so none of
          these are used until you choose.
        </p>
      )}
      <Choices
        legend="Which statement is this report about?"
        name={"passage-" + item.feedback_id}
        options={Object.fromEntries(
          item.choices.map((c) => [
            c.passage_id,
            `${item.label} · row ${c.row}: ${c.text || "Not shown, because it is private"}`,
          ]),
        )}
        value={passage}
        onChange={setPassage}
      />
      <FormError>{error}</FormError>
      <button className="plain-button" disabled={busy}>
        Save which statement
      </button>
    </form>
  );
}

function Report({ item, reviewer, openAccount, update }) {
  return (
    <li className="section-card">
      <div className="tk-heading">
        <h3>
          {item.material}: {item.topic_title}
        </h3>
        <span className="tk-badge">{STATUS[item.status]}</span>
      </div>
      <p>
        <strong>{KINDS[item.kind]}</strong>
      </p>
      <p className="tk-answer">{item.comment}</p>
      {item.target_kind === "expert" && (
        <p className="tk-hint">
          About a local account: {item.label}
          {item.row && ` · row ${item.row}`} · version {item.version}.{" "}
          {SOURCE[item.source_state]}
        </p>
      )}
      {item.statement && (
        <blockquote className="tk-answer">{item.statement}</blockquote>
      )}
      {item.target_kind === "published" && (
        <p className="tk-hint">
          About the published source{" "}
          <a href={item.link} target="_blank" rel="noreferrer noopener">
            {item.title || item.link}
          </a>
        </p>
      )}
      {item.outcome && (
        <p>
          <strong>Decision:</strong> {OUTCOMES[item.outcome]}
        </p>
      )}
      <ol className="tk-history">
        {item.events.map((e, i) => (
          <li key={i}>
            <strong>{ACTIONS[e.action]}</strong>
            {e.note && <p className="tk-answer">{e.note}</p>}
            <p className="tk-hint">
              {new Date(e.at).toLocaleString("en-IN")} · {e.by}
            </p>
          </li>
        ))}
      </ol>
      {reviewer && item.contribution_id && (
        <button
          className="plain-button tk-report"
          onClick={() => openAccount(item.contribution_id)}
        >
          Open the account
        </button>
      )}
      {reviewer && item.choices.length > 0 && item.status !== "open" && (
        <Identify item={item} update={update} />
      )}
      {reviewer && <Decide key={item.status} item={item} update={update} />}
    </li>
  );
}

export default function Feedback({ user, openAccount }) {
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");
  const [closed, setClosed] = useState(false);
  const reviewer = user.role === "reviewer";
  async function load() {
    setError("");
    try {
      setItems((await tekaimRequest("feedback")).feedback);
    } catch (e) {
      setError(e.message);
    }
  }
  useEffect(() => {
    load();
  }, []);
  if (error) return <ErrorBox message={error} retry={load} />;
  if (!items) return <Loading>Loading feedback…</Loading>;
  const done = (item) => ["resolved", "dismissed"].includes(item.status);
  const shown = items.filter((item) => done(item) === closed);
  return (
    <>
      <h2>Feedback on answers</h2>
      <div className="tk-actions tk-card">
        {[
          [false, "Waiting"],
          [true, "Finished"],
        ].map(([value, label]) => (
          <button
            key={label}
            className="plain-button"
            aria-pressed={closed === value}
            onClick={() => setClosed(value)}
          >
            {label} ({items.filter((item) => done(item) === value).length})
          </button>
        ))}
      </div>
      {!shown.length && (
        <Empty title="Nothing here">
          {reviewer
            ? "Reports about answers appear here."
            : "To report something, ask a question on a material’s page and use the buttons in the answer."}
        </Empty>
      )}
      <ul className="tk-list">
        {shown.map((item) => (
          <Report
            key={item.feedback_id}
            item={item}
            reviewer={reviewer}
            openAccount={openAccount}
            update={(next) =>
              setItems((old) =>
                old.map((x) => (x.feedback_id === next.feedback_id ? next : x)),
              )
            }
          />
        ))}
      </ul>
    </>
  );
}
