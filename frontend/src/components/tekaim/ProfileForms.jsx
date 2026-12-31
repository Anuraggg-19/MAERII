import React, { useState } from "react";
import { useWorkspace } from "../../contexts/Workspace";
import { tekaimRequest } from "../../services/api";
import {
  consentPayload,
  consentProblem,
  emptyConsent,
  emptyProfile,
  profilePayload,
  profileProblem,
  profileToForm,
} from "../../utils/tekaim";
import {
  Choices,
  Field,
  FormError,
  MaterialPicker,
  Select,
  useSubmit,
} from "./fields";

function ConsentFields({ value, onChange, options, role }) {
  const set = (key) => (next) => onChange({ ...value, [key]: next });
  const self = role === "expert";
  return (
    <section className="section-card tk-card">
      <h3>Consent</h3>
      {!self && (
        <p className="tk-hint">
          Read this aloud in the contributor’s language and wait for their
          answers.
        </p>
      )}
      <ul className="tk-statement">
        {options.consent.statement.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
      <label className="tk-choice tk-agree">
        <input
          type="checkbox"
          checked={value.collect}
          onChange={(e) => set("collect")(e.target.checked)}
        />
        <span>
          {self
            ? "I understand and agree to take part."
            : "The contributor understands and agrees to take part."}
        </span>
      </label>
      <Choices
        legend="Who may see this knowledge after it is reviewed?"
        name="audience"
        options={options.audiences}
        value={value.audience}
        onChange={set("audience")}
      />
      <Choices
        legend="How should the contributor be credited?"
        name="attribution"
        options={options.attributions}
        value={value.attribution}
        onChange={set("attribution")}
      />
      <label className="tk-choice tk-agree">
        <input
          type="checkbox"
          checked={value.use_in_answers}
          onChange={(e) => set("use_in_answers")(e.target.checked)}
        />
        <span>
          MAERII’s AI may use this knowledge in answers to the people chosen
          above. The words are sent to Google Gemini to help choose what answers
          a question, never the name, contact details, village or files. Works
          only with “Anyone who uses MAERII”. (Optional)
        </span>
      </label>
      {!self && (
        <Choices
          legend="How was consent given?"
          name="method"
          options={{
            verbal: options.methods.verbal,
            written: options.methods.written,
          }}
          value={value.method}
          onChange={set("method")}
        />
      )}
      <Field label="Language used to explain consent">
        <Select
          options={options.languages}
          value={value.explained_in}
          onChange={(e) => set("explained_in")(e.target.value)}
        />
      </Field>
    </section>
  );
}

function ProfileFields({ value, onChange, options, attribution, materials }) {
  const workspace = useWorkspace();
  const set = (key) => (next) => onChange({ ...value, [key]: next });
  const text = (key) => ({
    value: value[key],
    onChange: (e) => set(key)(e.target.value),
    autoComplete: "off",
  });
  return (
    <>
      <section className="section-card tk-card">
        <h3>About the contributor</h3>
        <Field
          label={attribution === "named" ? "Name" : "Name (optional)"}
          hint={
            attribution === "named"
              ? undefined
              : "Reviewers will not see this name."
          }
        >
          <input {...text("name")} maxLength="100" />
        </Field>
        <Choices
          legend="Kind of work"
          name="types"
          multiple
          options={options.contributor_types}
          value={value.contributor_types}
          onChange={set("contributor_types")}
        />
        <div className="tk-row">
          <Field label="Years of experience (optional)">
            <input
              {...text("years_experience")}
              type="number"
              min="0"
              max="90"
            />
          </Field>
          <Field label="Preferred language">
            <Select options={options.languages} {...text("language")} />
          </Field>
        </div>
        <Field
          label="Contact details (optional)"
          hint="For follow-up questions only. Never published."
        >
          <input {...text("contact")} maxLength="200" />
        </Field>
      </section>
      <section className="section-card tk-card">
        <h3>Location</h3>
        <p className="tk-hint">
          This gives the knowledge its local context. The exact place is not
          published.
        </p>
        <div className="tk-row">
          <Field label="State">
            <Select options={options.states} {...text("state")} />
          </Field>
          <Field label="District">
            <input {...text("district")} maxLength="100" />
          </Field>
          <Field label="Block (optional)">
            <input {...text("block")} maxLength="100" />
          </Field>
          <Field label="Village (optional)">
            <input {...text("village")} maxLength="100" />
          </Field>
        </div>
      </section>
      <section className="section-card tk-card">
        <h3>Knowledge</h3>
        <MaterialPicker
          materials={materials || workspace.materials}
          value={value.mfp_ids}
          onChange={set("mfp_ids")}
        />
      </section>
    </>
  );
}

function Actions({ busy, label, cancel }) {
  return (
    <div className="tk-actions">
      <button className="market-trigger" disabled={busy}>
        {busy ? "Saving…" : label}
      </button>
      {cancel && (
        <button type="button" className="plain-button" onClick={cancel}>
          Cancel
        </button>
      )}
    </div>
  );
}

const createProfile = async (body) =>
  (await tekaimRequest("profiles", { body })).profile;

// `create` and `materials` are given when registering without internet.
export function RegisterForm({
  role,
  options,
  done,
  cancel,
  create = createProfile,
  materials,
}) {
  const [consent, setConsent] = useState(emptyConsent);
  const [profile, setProfile] = useState(emptyProfile);
  const { busy, error, setError, submit } = useSubmit();
  function save(event) {
    event.preventDefault();
    const problem =
      consentProblem(consent, role) ||
      profileProblem(profile, consent.attribution);
    if (problem) return setError(problem);
    submit(async () => {
      done(
        await create({
          profile: profilePayload(profile),
          consent: consentPayload(consent, role, options.consent.version),
        }),
      );
    });
  }
  return (
    <form onSubmit={save} noValidate>
      <h2>
        {role === "expert" ? "Create your profile" : "Register an expert"}
      </h2>
      <ConsentFields
        value={consent}
        onChange={setConsent}
        options={options}
        role={role}
      />
      {consent.collect ? (
        <ProfileFields
          value={profile}
          onChange={setProfile}
          options={options}
          materials={materials}
          attribution={consent.attribution}
        />
      ) : (
        <p className="tk-hint">
          The rest of the form opens once consent is given.
        </p>
      )}
      <FormError>{error}</FormError>
      {consent.collect && (
        <Actions busy={busy} label="Save profile" cancel={cancel} />
      )}
      {!consent.collect && cancel && (
        <button type="button" className="plain-button" onClick={cancel}>
          Cancel
        </button>
      )}
    </form>
  );
}

export function EditForm({ profile, options, done, cancel }) {
  const [form, setForm] = useState(() => profileToForm(profile));
  const { busy, error, setError, submit } = useSubmit();
  function save(event) {
    event.preventDefault();
    const problem = profileProblem(form, profile.consent.attribution);
    if (problem) return setError(problem);
    submit(async () => {
      const result = await tekaimRequest("profiles/" + profile.profile_id, {
        method: "PUT",
        body: profilePayload(form),
      });
      done(result.profile);
    });
  }
  return (
    <form onSubmit={save} noValidate>
      <h2>Edit profile</h2>
      <ProfileFields
        value={form}
        onChange={setForm}
        options={options}
        attribution={profile.consent.attribution}
      />
      <FormError>{error}</FormError>
      <Actions busy={busy} label="Save changes" cancel={cancel} />
    </form>
  );
}

export function ConsentForm({ profile, role, options, done, cancel, record }) {
  const send =
    record ||
    (async (body) =>
      (await tekaimRequest(`profiles/${profile.profile_id}/consent`, { body }))
        .profile);
  const [consent, setConsent] = useState(emptyConsent);
  const { busy, error, setError, submit } = useSubmit();
  function save(event) {
    event.preventDefault();
    const problem = consentProblem(consent, role);
    if (problem) return setError(problem);
    submit(async () => {
      done(await send(consentPayload(consent, role, options.consent.version)));
    });
  }
  return (
    <form onSubmit={save} noValidate>
      <h2>Record new consent choices</h2>
      <ConsentFields
        value={consent}
        onChange={setConsent}
        options={options}
        role={role}
      />
      <FormError>{error}</FormError>
      <Actions busy={busy} label="Save consent" cancel={cancel} />
    </form>
  );
}
