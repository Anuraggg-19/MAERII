import React, { useState } from "react";
import { Section } from "../common";
import { Field, FormError, useSubmit } from "./fields";
import { StatusBadge } from "./KnowledgeView";

export function SideBySide({ items }) {
  return (
    <div className="tk-change">
      {items.map(([name, text]) => (
        <div key={name}>
          <span className="tk-hint">{name}</span>
          <p className="tk-answer">{text || "Not answered"}</p>
        </div>
      ))}
    </div>
  );
}

// Every difference between a correction and the version it replaces.
export function Changes({ changes }) {
  if (!changes.length)
    return <p>Nothing has been changed from the approved version yet.</p>;
  return (
    <ul className="tk-list">
      {changes.map((c, i) => (
        <li key={i}>
          <strong>
            {c.section}: {c.label}
          </strong>
          <SideBySide
            items={[
              ["Before", c.before],
              ["After", c.after],
            ]}
          />
        </li>
      ))}
    </ul>
  );
}

export function Versions({ versions, current, open }) {
  if (versions.length < 2) return null;
  return (
    <Section title="Versions">
      <ul className="tk-list">
        {versions.map((v) => (
          <li className="tk-heading" key={v.contribution_id}>
            <div>
              <strong>Version {v.version}</strong>{" "}
              <StatusBadge status={v.status} />
              {v.correction_reason && (
                <p className="tk-hint">
                  Reason for the correction: {v.correction_reason}
                </p>
              )}
            </div>
            {v.contribution_id === current ? (
              <span className="tk-hint">Shown here</span>
            ) : (
              // A reviewer cannot open a draft, so only submitted versions get a button.
              v.status !== "draft" && (
                <button
                  className="plain-button"
                  onClick={() => open(v.contribution_id)}
                >
                  Open version {v.version}
                </button>
              )
            )}
          </li>
        ))}
      </ul>
    </Section>
  );
}

// One text box with one action, used for corrections and requests.
export function ReasonForm({ title, label, hint, action, send }) {
  const [text, setText] = useState("");
  const { busy, error, submit } = useSubmit();
  return (
    <Section title={title}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          submit(() => send(text));
        }}
      >
        <Field label={label} hint={hint}>
          <textarea
            rows="2"
            required
            minLength="5"
            maxLength="500"
            value={text}
            onChange={(e) => setText(e.target.value)}
          />
        </Field>
        <FormError>{error}</FormError>
        <button className="plain-button" disabled={busy}>
          {busy ? "Please wait…" : action}
        </button>
      </form>
    </Section>
  );
}
