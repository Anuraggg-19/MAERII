import React, { useState } from "react";
import { tekaimRequest } from "../../services/api";
import { Loading } from "../common";
import { statementKey, statementTarget } from "../../utils/tekaim";
import { ReportButton } from "./Feedback";
import { Field, FormError, useSubmit } from "./fields";

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

function Statement({ statement, source, report }) {
  const expert = statement.kind === "expert";
  return (
    <li className={"tk-statement-item " + statement.kind}>
      <span className={"tk-badge" + (source.sample ? " tk-sample" : "")}>
        {source.sample
          ? "Made-up sample"
          : expert
            ? "From a local contributor"
            : "From a published source"}
      </span>
      {statement.label && <p className="tk-hint">{statement.label}</p>}
      <blockquote className="tk-answer">{statement.text}</blockquote>
      <p className="tk-hint">
        {expert ? (
          `${source.credit} (${source.plant_part.toLowerCase()})`
        ) : (
          <>
            Search excerpt from{" "}
            <a href={source.link} target="_blank" rel="noreferrer noopener">
              {source.title}
            </a>
            {source.date && `, dated ${source.date}`}
          </>
        )}
      </p>
      <ReportButton
        {...report}
        subject={statement.label || source.title}
        target={
          expert
            ? statementTarget(source, statement.label)
            : { kind: "published", link: source.link, title: source.title }
        }
      />
    </li>
  );
}

function Gaps({ section, search }) {
  const has = (kind) => section.statements.some((s) => s.kind === kind);
  return (
    <>
      {!has("expert") && (
        <p className="tk-hint">No verified local account of this yet.</p>
      )}
      {!has("published") && (
        <p className="tk-hint">
          {search === "unavailable"
            ? "Published sources could not be searched just now."
            : "No suitable published source was found."}
        </p>
      )}
    </>
  );
}

function Answer({ answer, mfpId }) {
  const sources = Object.fromEntries(answer.sources.map((s) => [s.id, s]));
  const count = answer.expert_accounts;
  const samples = answer.sample_accounts;
  return (
    <div className="tk-stack" aria-live="polite">
      {answer.notice && <p className="tk-ask-note">{answer.notice}</p>}
      <p className="tk-ask-note">
        {count === 0
          ? `No verified local account is available${answer.state ? " from " + answer.state : ""} for this question yet.`
          : `Based on ${plural(count, "verified local account")}. This is personal experience, not the practice of every community.`}{" "}
        Everything below is in the source’s own words. Published text is a short
        search excerpt, so open the link to check it.
      </p>
      {samples > 0 && (
        <p className="tk-ask-note tk-sample">
          This answer includes {plural(samples, "made-up sample account")} for
          demonstration. They are not real knowledge, so do not rely on them.
        </p>
      )}
      {answer.sections.map((s) => (
        <section key={s.topic}>
          <h4>{s.title}</h4>
          <ul className="tk-list">
            {s.statements.map((x) => (
              <Statement
                key={
                  x.kind === "expert"
                    ? statementKey(sources[x.source])
                    : sources[x.source].link
                }
                statement={x}
                source={sources[x.source]}
                report={{
                  mfpId,
                  topic: s.topic,
                  chosenByAi: answer.chosen_by_ai,
                }}
              />
            ))}
          </ul>
          {answer.asked_topics.includes(s.topic) && (
            <Gaps section={s} search={answer.published_search} />
          )}
          <ReportButton
            mfpId={mfpId}
            topic={s.topic}
            chosenByAi={answer.chosen_by_ai}
            subject={s.title}
          />
        </section>
      ))}
    </div>
  );
}

// Keeps the question when the visitor moves to the material it is about.
let carried = null;

// Open to every visitor; the server uses only verified, public knowledge.
export default function AskPanel({ material, openMaterial }) {
  const [question, setQuestion] = useState(() =>
    carried?.id === material.mfp_id ? carried.text : "",
  );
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
      {answer?.status === "clarify" && (
        <div className="tk-ask-note tk-clarify" role="status">
          <p>{answer.message}</p>
          {answer.suggestion && (
            <button
              className="plain-button"
              onClick={() => {
                carried = {
                  id: answer.suggestion.mfp_id,
                  text: answer.question,
                };
                openMaterial(answer.suggestion.mfp_id);
              }}
            >
              Open {answer.suggestion.name}
            </button>
          )}
        </div>
      )}
      {answer?.status === "answered" && (
        <Answer answer={answer} mfpId={material.mfp_id} />
      )}
    </section>
  );
}
