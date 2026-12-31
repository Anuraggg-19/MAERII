import React from "react";
import { isAnswered } from "../../utils/tekaim";
import { Section } from "../common";
import { Preview } from "./Media";

export const STATUS = {
  draft: "Draft",
  submitted: "Waiting for review",
  under_review: "Under review",
  verified: "Verified",
  rejected: "Not approved",
  on_hold: "On hold",
  superseded: "Replaced",
};
const ACTIONS = {
  submit: "Submitted for review",
  start: "Review started",
  verify: "Verified",
  return: "Returned for changes",
  reject: "Not approved",
  hold: "Put on hold: not used in answers",
  release: "Back in use",
  correct: "Correction started",
  request: "Correction asked for",
  supersede: "Replaced by a newer version",
};
const when = (value) => new Date(value).toLocaleString("en-IN");

export function StatusBadge({ status }) {
  const tone =
    {
      verified: "given",
      rejected: "withdrawn",
      on_hold: "withdrawn",
    }[status] || "";
  return <span className={"tk-badge " + tone}>{STATUS[status]}</span>;
}
export function History({ events }) {
  return (
    <ol className="tk-history">
      {events.map((e, i) => (
        <li key={i}>
          <strong>{ACTIONS[e.action]}</strong>
          {e.note && <p className="tk-answer">{e.note}</p>}
          <p className="tk-hint">
            {when(e.at)} · {e.by}
          </p>
        </li>
      ))}
    </ol>
  );
}
function Answer({ question, value }) {
  if (question.kind === "group")
    return value.map((row, index) => (
      <div className="tk-group" key={index}>
        <strong>
          {question.item} {index + 1}
        </strong>
        <Answers questions={question.fields} answers={row} />
      </div>
    ));
  return (
    <p className="tk-answer">
      {Array.isArray(value) ? value.join(", ") : String(value)}
    </p>
  );
}
function Answers({ questions, answers }) {
  return (
    <dl className="tk-details">
      {questions
        .filter((q) => isAnswered(answers[q.id]))
        .map((q) => (
          <div key={q.id}>
            <dt>{q.label}</dt>
            <dd>
              <Answer question={q} value={answers[q.id]} />
            </dd>
          </div>
        ))}
    </dl>
  );
}
// Read-only view of one account, shared by contributors and reviewers.
export default function KnowledgeView({ item, stages }) {
  return (
    <>
      {item.sections.map((s) => {
        const answered = s.questions.some((q) =>
          isAnswered(item.answers[q.id]),
        );
        return (
          <Section title={s.title} key={s.id}>
            {item.restricted_sections.includes(s.id) && (
              <p className="tk-badge tk-private">Private: MAERII team only</p>
            )}
            {answered ? (
              <Answers questions={s.questions} answers={item.answers} />
            ) : (
              <p className="tk-hint">Not answered</p>
            )}
          </Section>
        );
      })}
      {item.media.length > 0 && (
        <Section title="Photos and files">
          <ul className="tk-media">
            {item.media.map((m, i) => {
              const name = m.caption || `${stages[m.stage]} (file ${i + 1})`;
              return (
                <li key={m.media_id}>
                  <Preview item={m} name={name} />
                  <strong>{name}</strong>
                  <p className="tk-hint">
                    {stages[m.stage]}
                    {m.private && " · Private: MAERII team only"}
                  </p>
                </li>
              );
            })}
          </ul>
        </Section>
      )}
    </>
  );
}
