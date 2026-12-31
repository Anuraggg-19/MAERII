import React, { useEffect, useRef, useState } from "react";
import { sectionProgress, toggle } from "../../utils/tekaim";
import { Choices, Field, Select } from "./fields";
import Media from "./Media";
import SubmitStep from "./SubmitStep";
import { onlineSaver, useDraft } from "./useDraft";

const asOptions = (list) => Object.fromEntries(list.map((x) => [x, x]));

function Question({ question, value, onChange }) {
  const { label, hint, kind } = question;
  if (kind === "group")
    return (
      <Group question={question} value={value || []} onChange={onChange} />
    );
  if (kind === "multi")
    return (
      <div className="tk-columns">
        <Choices
          legend={label}
          multiple
          options={asOptions(question.options)}
          value={value || []}
          onChange={onChange}
        />
      </div>
    );
  let input;
  if (kind === "choice")
    input = (
      <Select
        options={question.options}
        value={value ?? ""}
        onChange={(e) => onChange(e.target.value || null)}
      />
    );
  else if (kind === "number")
    input = (
      <input
        type="number"
        min="0"
        step="any"
        value={value ?? ""}
        onChange={(e) =>
          onChange(e.target.value === "" ? null : Number(e.target.value))
        }
      />
    );
  else {
    const props = {
      value: value ?? "",
      onChange: (e) => onChange(e.target.value),
      autoComplete: "off",
    };
    input =
      kind === "long" ? (
        <textarea rows="3" maxLength="4000" {...props} />
      ) : (
        <input maxLength="300" {...props} />
      );
  }
  return (
    <Field label={label} hint={hint}>
      {input}
    </Field>
  );
}

function Group({ question, value, onChange }) {
  const { label, item, fields, max } = question;
  const update = (index, key, next) =>
    onChange(value.map((r, i) => (i === index ? { ...r, [key]: next } : r)));
  return (
    <fieldset className="tk-field">
      <legend>{label}</legend>
      {value.map((row, index) => (
        <fieldset className="tk-group" key={index}>
          <legend>
            {item} {index + 1}
          </legend>
          {fields.map((field) => (
            <Question
              key={field.id}
              question={field}
              value={row[field.id]}
              onChange={(next) => update(index, field.id, next)}
            />
          ))}
          <button
            type="button"
            className="plain-button"
            onClick={() => onChange(value.filter((_, i) => i !== index))}
          >
            Remove {item.toLowerCase()} {index + 1}
          </button>
        </fieldset>
      ))}
      {value.length < max && (
        <button
          type="button"
          className="plain-button"
          onClick={() => onChange([...value, {}])}
        >
          Add a {item.toLowerCase()}
        </button>
      )}
    </fieldset>
  );
}

function SaveStatus({ status, error, save, reload }) {
  const text = {
    saved: "All answers saved",
    saving: "Saving…",
    unsaved: "Not saved yet…",
    device: "Saved on this device",
  }[status];
  if (text)
    return (
      <p className="tk-save" role="status">
        {text}
      </p>
    );
  if (status === "waiting")
    return (
      <div className="tk-ask-note" role="status">
        <p>
          There is no connection. Your answers are saved on this device and
          waiting to be sent.
        </p>
        <button type="button" className="plain-button" onClick={save}>
          Try sending now
        </button>
      </div>
    );
  return (
    <div className="tk-error" role="alert">
      <p>
        {status === "conflict"
          ? "This draft was changed in another window or device, so your latest changes here were not saved. Copy anything you need before opening the newer version."
          : `Your latest answers are not saved. ${error}`}
      </p>
      <button
        type="button"
        className="plain-button"
        onClick={status === "conflict" ? reload : save}
      >
        {status === "conflict" ? "Open the newer version" : "Try saving again"}
      </button>
    </div>
  );
}

export default function Questionnaire({
  contribution,
  options,
  own,
  close,
  reload,
  person,
  device,
}) {
  const { sections } = contribution;
  const [step, setStep] = useState(0);
  // `device` is given for an interview that is recorded without internet.
  const [saver] = useState(
    () =>
      device?.save ||
      onlineSaver(contribution, person, options.questionnaire_version),
  );
  const { draft, change, save, status, error, revision } = useDraft(
    contribution,
    saver,
    device ? "device" : "saved",
  );
  const returned = (contribution.events || []).findLast(
    (e) => e.action === "return",
  );
  const [media, setMedia] = useState(contribution.media);
  const files = sections.length;
  const last = files + 1;
  const lastTitle = device ? "Finish" : "Check and submit";
  const heading = useRef(null);
  const moved = useRef(false);
  useEffect(() => {
    if (moved.current) heading.current?.focus();
    moved.current = true;
  }, [step]);
  const section = sections[step];
  const setAnswer = (id) => (value) =>
    change({ answers: { ...draft.answers, [id]: value } });
  return (
    <>
      <div className="tk-heading">
        <h2>{contribution.material}</h2>
        <span className="tk-badge">Draft</span>
      </div>
      {contribution.parent_id && (
        <div className="tk-ask-note">
          <strong>Correction, version {contribution.version}:</strong>
          <p className="tk-answer">{contribution.correction_reason}</p>
          <p className="tk-hint">
            The approved version is not changed until a reviewer approves this
            one.
          </p>
        </div>
      )}
      <p className="tk-hint">
        Answer what you can and skip the rest. Answers save on their own, and
        you can come back later.
      </p>
      {returned && (
        <div className="tk-error" role="note">
          <strong>The reviewer asked for changes:</strong>
          <p className="tk-answer">{returned.note}</p>
        </div>
      )}
      <nav className="tk-steps" aria-label="Sections">
        {sections.map((s, index) => {
          const { answered, total } = sectionProgress(s, draft.answers);
          return (
            <button
              type="button"
              className="plain-button"
              key={s.id}
              aria-current={index === step ? "step" : undefined}
              onClick={() => setStep(index)}
            >
              {s.title}
              <span className="tk-hint">
                {answered} of {total} answered
              </span>
            </button>
          );
        })}
        <button
          type="button"
          className="plain-button"
          aria-current={step === files ? "step" : undefined}
          onClick={() => setStep(files)}
        >
          Photos and files
          <span className="tk-hint">{media.length} added</span>
        </button>
        <button
          type="button"
          className="plain-button"
          aria-current={step === last ? "step" : undefined}
          onClick={() => setStep(last)}
        >
          {lastTitle}
          <span className="tk-hint">Last step</span>
        </button>
      </nav>
      <section className="section-card tk-card">
        <h3 ref={heading} tabIndex="-1">
          {section
            ? section.title
            : step === files
              ? "Photos and files"
              : lastTitle}
        </h3>
        {step === last && device && device.finish}
        {step === last && !device && (
          <SubmitStep
            contribution={contribution}
            own={own}
            save={save}
            revision={revision}
            openSection={(id) =>
              setStep(sections.findIndex((s) => s.id === id))
            }
            done={close}
          />
        )}
        {step === files && (
          <Media
            contribution={contribution}
            media={media}
            setMedia={setMedia}
            settings={options.media}
            store={device?.files}
          />
        )}
        {section?.questions.map((question) => (
          <Question
            key={question.id}
            question={question}
            value={draft.answers[question.id]}
            onChange={setAnswer(question.id)}
          />
        ))}
        {section && (
          <label className="tk-choice tk-agree">
            <input
              type="checkbox"
              checked={draft.restricted_sections.includes(section.id)}
              onChange={() =>
                change({
                  restricted_sections: toggle(
                    draft.restricted_sections,
                    section.id,
                  ),
                })
              }
            />
            <span>
              Keep this section private: only the MAERII team may see it,
              whatever the consent says.
            </span>
          </label>
        )}
      </section>
      <SaveStatus status={status} error={error} save={save} reload={reload} />
      <div className="tk-actions">
        {step > 0 && (
          <button
            type="button"
            className="plain-button"
            onClick={() => setStep(step - 1)}
          >
            Previous
          </button>
        )}
        {step < last && (
          <button
            type="button"
            className="market-trigger"
            onClick={() => setStep(step + 1)}
          >
            Next section
          </button>
        )}
        <button
          type="button"
          className="plain-button"
          onClick={async () => {
            if (await save()) close();
          }}
        >
          Save and close
        </button>
      </div>
    </>
  );
}
