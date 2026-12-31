import React, { useState } from "react";
import { tekaimRequest } from "../../services/api";
import { Section } from "../common";
import { SideBySide } from "./Corrections";
import { Choices, Field, FormError, useSubmit } from "./fields";
import { STATUS } from "./KnowledgeView";

const FINDINGS = {
  contradiction: "Possible disagreement",
  duplicate: "Possible repeat",
  context: "Not enough information to compare",
  conditions: "Different, and so are the circumstances",
};
const DECISIONS = {
  distinct: "Different: keep both as separate knowledge",
  duplicate: "The same knowledge recorded twice: link them",
  unresolved: "Not settled: keep both and note the open question",
};
const DECIDED = {
  distinct: "Kept as separate knowledge",
  duplicate: "Linked as the same knowledge",
  unresolved: "Not settled, both kept",
};

function DecisionForm({ review, other, update, cancel }) {
  const [decision, setDecision] = useState("");
  const [note, setNote] = useState("");
  const { busy, error, setError, submit } = useSubmit();
  return (
    <form
      className="tk-group"
      onSubmit={(e) => {
        e.preventDefault();
        if (!decision) return setError("Choose how the two accounts relate.");
        submit(async () =>
          update(
            (
              await tekaimRequest(
                `reviews/${review.contribution_id}/comparisons/${other.contribution_id}`,
                {
                  body: {
                    decision,
                    note,
                    basis: other.basis,
                    revision: other.comparison_revision,
                  },
                },
              )
            ).review,
          ),
        );
      }}
    >
      <Choices
        legend="How do these two accounts relate?"
        name={"relation-" + other.contribution_id}
        options={DECISIONS}
        value={decision}
        onChange={setDecision}
      />
      <Field
        label="Reason"
        hint="Only reviewers see this. Neither account is changed or deleted. Linked accounts count as one in answers."
      >
        <textarea
          rows="2"
          required
          maxLength="2000"
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      </Field>
      <FormError>{error}</FormError>
      <div className="tk-actions">
        <button className="plain-button" disabled={busy}>
          {busy ? "Saving…" : "Save decision"}
        </button>
        <button type="button" className="plain-button" onClick={cancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function Other({ review, other, open, update }) {
  const [deciding, setDeciding] = useState(false);
  const { decision } = other;
  return (
    <li>
      <div className="tk-heading">
        <span>
          <strong>
            {[other.district, other.state].filter(Boolean).join(", ")}
          </strong>{" "}
          · {STATUS[other.status]}
          {other.version > 1 && ` · Version ${other.version}`}
          {other.same_contributor && " · Same contributor"}
        </span>
        <button
          className="plain-button"
          onClick={() => open(other.contribution_id)}
        >
          Open account
        </button>
      </div>
      {!other.flags.length && (
        <p className="tk-hint">
          Nothing noticed automatically. Please still read both.
        </p>
      )}
      <ul className="tk-checks">
        {other.flags.map((f, i) => (
          <li className="note" key={i}>
            <strong>{FINDINGS[f.kind]}</strong>
            {f.label && <span className="tk-hint"> {f.label}</span>}
            <p>{f.text}</p>
            {f.here && (
              <SideBySide
                items={[
                  ["This account", f.here],
                  ["The other account", f.there],
                ]}
              />
            )}
          </li>
        ))}
      </ul>
      {decision && (
        <div className="tk-ask-note">
          <strong>
            {decision.current
              ? "Reviewer decision"
              : "Decided about an earlier text, please look again"}
          </strong>
          <ol className="tk-history">
            {decision.events.map((e, i) => (
              <li key={i}>
                {DECIDED[e.action]}
                <p className="tk-answer">{e.note}</p>
                <p className="tk-hint">
                  {new Date(e.at).toLocaleString("en-IN")} · {e.by}
                </p>
              </li>
            ))}
          </ol>
        </div>
      )}
      {!other.can_compare ? (
        <p className="tk-hint">
          You recorded one of these yourself, so another reviewer must decide.
        </p>
      ) : deciding ? (
        <DecisionForm
          review={review}
          other={other}
          update={(next) => {
            setDeciding(false);
            update(next);
          }}
          cancel={() => setDeciding(false)}
        />
      ) : (
        <button
          className="plain-button tk-report"
          onClick={() => setDeciding(true)}
        >
          {decision ? "Change decision" : "Record a decision"}
        </button>
      )}
    </li>
  );
}

export default function Comparisons({ review, open, update }) {
  return (
    <Section title="Other accounts of this material">
      {!review.related.length && <p className="tk-hint">None yet.</p>}
      {review.related.length > 0 && (
        <p className="tk-hint">
          These are automatic hints, not facts. A difference can be a valid
          local practice. If something is missing, ask the contributor using the
          actions below.
        </p>
      )}
      <ul className="tk-list">
        {review.related.map((other) => (
          <Other
            key={other.contribution_id}
            review={review}
            other={other}
            open={open}
            update={update}
          />
        ))}
      </ul>
    </Section>
  );
}
