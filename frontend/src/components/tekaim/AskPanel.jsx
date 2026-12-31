import React, { useState } from "react";
import { tekaimRequest } from "../../services/api";
import { Loading } from "../common";
import { Field, FormError, useSubmit } from "./fields";

function Statement({ statement, sources }) {
  const expert = statement.kind === "expert";
  const sample = statement.sources.some((id) => sources[id].sample);
  return (
    <li className={"tk-statement-item " + statement.kind}>
      <span className={"tk-badge" + (sample ? " tk-sample" : "")}>
        {sample
          ? "Made-up sample"
          : expert
            ? "From a local contributor"
            : "From published sources"}
      </span>
      <p className="tk-answer">{statement.text}</p>
      <p className="tk-hint">
        {statement.sources.map((id, i) => {
          const source = sources[id];
          return (
            <React.Fragment key={id}>
              {i > 0 && "; "}
              {source.kind === "expert" ? (
                `${source.credit} (${source.plant_part.toLowerCase()})`
              ) : (
                <a href={source.link} target="_blank" rel="noreferrer noopener">
                  {source.title || source.site}
                </a>
              )}
            </React.Fragment>
          );
        })}
      </p>
      {statement.quotes.length > 0 && (
        <details>
          <summary>Exact words used</summary>
          {statement.quotes.map((q, i) => (
            <blockquote key={i}>{q}</blockquote>
          ))}
        </details>
      )}
    </li>
  );
}

function Answer({ answer }) {
  const sources = Object.fromEntries(answer.sources.map((s) => [s.id, s]));
  const count = answer.expert_accounts;
  const samples = answer.sample_accounts;
  const empty = answer.sections.every((s) => !s.statements.length);
  return (
    <div className="tk-stack" aria-live="polite">
      <p className="tk-ask-note">
        {count === 0
          ? `No verified local account is available${answer.state ? " from " + answer.state : ""} for this question yet.`
          : `Based on ${count} verified local account${count === 1 ? "" : "s"}. This is personal experience, not the practice of every community.`}{" "}
        Published statements come from short search excerpts, so open the link
        to check them.
      </p>
      {samples > 0 && (
        <p className="tk-ask-note tk-sample">
          This answer includes {samples} made-up sample
          {samples === 1 ? " account" : " accounts"} for demonstration. They are
          not real knowledge, so do not rely on them.
        </p>
      )}
      {!answer.written_by_ai && !empty && (
        <p className="tk-ask-note">
          The AI could not write a checked answer, so the sources’ own words are
          shown.
        </p>
      )}
      {empty && !answer.sections.length && (
        <p>MAERII has no evidence to answer this.</p>
      )}
      {answer.sections.map((s) => (
        <section key={s.topic}>
          <h4>{s.title}</h4>
          {s.statements.length ? (
            <ul className="tk-list">
              {s.statements.map((x, i) => (
                <Statement key={i} statement={x} sources={sources} />
              ))}
            </ul>
          ) : (
            <p className="tk-hint">Not known yet: no evidence was found.</p>
          )}
        </section>
      ))}
    </div>
  );
}

// Open to every visitor; the server uses only verified, public knowledge.
export default function AskPanel({ material }) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState(null);
  const { busy, error, submit } = useSubmit();
  const name = material.name.replace(/\s*\(.*\)/, "");
  const examples = [
    `What are the traditional methods used by tribal communities for collecting, drying and preserving ${name}?`,
    `What prices and buyers are reported for ${name}?`,
  ];
  const ask = (text) =>
    submit(async () => {
      setAnswer(null);
      setAnswer(
        await tekaimRequest("ask", {
          body: { mfp_id: material.mfp_id, question: text },
          timeout: 120000,
        }),
      );
    });
  return (
    <section className="section-card tk-card tk-ask">
      <h3>Ask about {material.name}</h3>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          ask(question);
        }}
      >
        <Field
          label="Your question"
          hint="Answered from verified local knowledge and published sources. Your question is sent to Google Gemini, so leave out personal details."
        >
          <textarea
            rows="2"
            required
            minLength="5"
            maxLength="500"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
          />
        </Field>
        <div className="tk-actions">
          <button className="market-trigger" disabled={busy}>
            {busy ? "Finding evidence…" : "Ask"}
          </button>
        </div>
        <p className="tk-hint">Examples:</p>
        <div className="tk-actions">
          {examples.map((text) => (
            <button
              type="button"
              className="plain-button tk-example"
              key={text}
              disabled={busy}
              onClick={() => {
                setQuestion(text);
                ask(text);
              }}
            >
              {text}
            </button>
          ))}
        </div>
      </form>
      <FormError>{error}</FormError>
      {busy && <Loading>Reading the sources…</Loading>}
      {answer && <Answer answer={answer} />}
    </section>
  );
}
