import React, { useState } from "react";
import { tekaimRequest } from "../../services/api";
import { Section, Tags } from "../common";
import { FormError, useSubmit } from "./fields";

export function profileName(profile) {
  if (profile.name) return profile.name;
  return "Unnamed contributor " + profile.profile_id.slice(0, 8);
}
export function ConsentBadge({ consent }) {
  const given = consent.status === "given";
  return (
    <span className={"tk-badge " + (given ? "given" : "withdrawn")}>
      {given ? "Consent given" : "Consent withdrawn"}
    </span>
  );
}
// Made-up demonstration data must never look like a real person's knowledge.
export function SampleBadge({ show }) {
  return show ? (
    <span className="tk-badge tk-sample">Made-up sample</span>
  ) : null;
}
function describe(consent, options) {
  if (consent.status === "withdrawn") return "Withdrawn";
  return [
    options.audiences[consent.audience],
    options.attributions[consent.attribution],
    consent.use_in_answers ? "AI answers allowed" : "AI answers not allowed",
  ].join(" · ");
}
function Details({ rows }) {
  return (
    <dl className="tk-details">
      {rows.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value ?? "Not given"}</dd>
        </div>
      ))}
    </dl>
  );
}
export default function ProfileView({ profile, options, onChange, onEdit }) {
  const [confirming, setConfirming] = useState(false);
  const { busy, error, submit } = useSubmit();
  const c = profile.consent;
  const withdrawn = c.status === "withdrawn";
  const hidden = withdrawn && !profile.state;
  return (
    <>
      <div className="tk-heading">
        <h2>{profileName(profile)}</h2>
        <SampleBadge show={profile.sample} />
        <ConsentBadge consent={c} />
      </div>
      {hidden ? (
        <p>
          This contributor withdrew consent, so their details are not shown.
        </p>
      ) : (
        <div className="section-grid">
          <Section title="About">
            <Details
              rows={[
                [
                  "Kind of work",
                  profile.contributor_types
                    .map((t) => options.contributor_types[t])
                    .join(", "),
                ],
                ["Years of experience", profile.years_experience],
                ["Preferred language", profile.language],
                ["Contact", profile.contact],
              ]}
            />
          </Section>
          <Section title="Location">
            <Details
              rows={[
                ["State", profile.state],
                ["District", profile.district],
                ["Block", profile.block],
                ["Village", profile.village],
              ]}
            />
          </Section>
          <Section title="Materials">
            <Tags items={profile.materials} />
          </Section>
        </div>
      )}
      <Section title="Consent history">
        <ol className="tk-history">
          {profile.consent_history.map((item) => (
            <li key={item.version}>
              <strong>{describe(item, options)}</strong>
              <br />
              <span className="tk-hint">
                {new Date(item.recorded_at).toLocaleString("en-IN")} · recorded
                by {item.recorded_by}
                {item.method && " · " + options.methods[item.method]}
              </span>
            </li>
          ))}
        </ol>
      </Section>
      {profile.can_edit && (
        <div className="tk-actions">
          {!withdrawn && (
            <button className="market-trigger" onClick={() => onEdit("edit")}>
              Edit profile
            </button>
          )}
          <button className="plain-button" onClick={() => onEdit("consent")}>
            {withdrawn ? "Give consent again" : "Change consent"}
          </button>
          {!withdrawn && !confirming && (
            <button
              className="plain-button"
              onClick={() => setConfirming(true)}
            >
              Withdraw consent
            </button>
          )}
        </div>
      )}
      {confirming && !withdrawn && (
        <div className="section-card tk-card" role="alert">
          <p>
            MAERII will stop using this contributor’s knowledge and reviewers
            will no longer see these details. The saved record is kept. Withdraw
            consent?
          </p>
          <div className="tk-actions">
            <button
              className="market-trigger"
              disabled={busy}
              onClick={() =>
                submit(async () => {
                  const result = await tekaimRequest(
                    `profiles/${profile.profile_id}/withdraw`,
                    { method: "POST" },
                  );
                  setConfirming(false);
                  onChange(result.profile);
                })
              }
            >
              Yes, withdraw
            </button>
            <button
              className="plain-button"
              onClick={() => setConfirming(false)}
            >
              Keep consent
            </button>
          </div>
        </div>
      )}
      <FormError>{error}</FormError>
    </>
  );
}
