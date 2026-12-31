import React, { useEffect, useState } from "react";
import { tekaimRequest } from "../../services/api";
import { ErrorBox, Loading, Section } from "../common";
import { StatusBadge } from "./KnowledgeView";
import { Choices, FormError, useSubmit } from "./fields";

function StartForm({ profile, options, open, cancel }) {
  const types = profile.contributor_types;
  const [material, setMaterial] = useState(String(profile.mfp_ids[0]));
  const [roles, setRoles] = useState(types);
  const { busy, error, submit } = useSubmit();
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        submit(async () => {
          const result = await tekaimRequest("contributions", {
            body: {
              profile_id: profile.profile_id,
              mfp_id: Number(material),
              roles,
            },
          });
          open(result.contribution);
        });
      }}
    >
      <Choices
        legend="Which material is this about?"
        name="material"
        options={Object.fromEntries(
          profile.mfp_ids.map((id, i) => [id, profile.materials[i]]),
        )}
        value={material}
        onChange={setMaterial}
      />
      <Choices
        legend="Which work will be described? This decides the questions."
        multiple
        options={Object.fromEntries(
          types.map((t) => [t, options.contributor_types[t]]),
        )}
        value={roles}
        onChange={setRoles}
      />
      <FormError>{error}</FormError>
      <div className="tk-actions">
        <button className="market-trigger" disabled={busy || !roles.length}>
          {busy ? "Opening…" : "Start questionnaire"}
        </button>
        <button type="button" className="plain-button" onClick={cancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}

export default function Contributions({ profile, options, open }) {
  const [items, setItems] = useState(null);
  const [loadError, setLoadError] = useState("");
  const [starting, setStarting] = useState(false);
  const [confirming, setConfirming] = useState("");
  const { busy, error, submit } = useSubmit();
  const active = profile.consent.status === "given";
  async function load() {
    setLoadError("");
    try {
      setItems(
        (await tekaimRequest(`profiles/${profile.profile_id}/contributions`))
          .contributions,
      );
    } catch (e) {
      setLoadError(e.message);
    }
  }
  useEffect(() => {
    load();
  }, [profile.profile_id]);
  const show = (id) =>
    submit(async () =>
      open((await tekaimRequest("contributions/" + id)).contribution),
    );
  const remove = (id) =>
    submit(async () => {
      await tekaimRequest("contributions/" + id, { method: "DELETE" });
      setItems((old) => old.filter((c) => c.contribution_id !== id));
      setConfirming("");
    });
  return (
    <Section title="Knowledge shared">
      {loadError && <ErrorBox message={loadError} retry={load} />}
      {!items && !loadError && <Loading />}
      {items && !items.length && !starting && (
        <p className="tk-hint">Nothing recorded yet.</p>
      )}
      <ul className="tk-list">
        {(items || []).map((c) => (
          <li className="tk-heading" key={c.contribution_id}>
            <div>
              <strong>{c.material}</strong> <StatusBadge status={c.status} />
              {(c.version > 1 || c.status === "superseded") && (
                <span className="tk-hint"> Version {c.version}</span>
              )}
              {c.change_requested &&
                ["verified", "on_hold"].includes(c.status) && (
                  <div>A reviewer asked for a correction.</div>
                )}
              <div className="tk-hint">
                {c.roles.map((r) => options.contributor_types[r]).join(", ")} ·
                last saved {new Date(c.updated_at).toLocaleString("en-IN")}
              </div>
            </div>
            {confirming === c.contribution_id ? (
              <div className="tk-actions" role="alert">
                <span>Delete this draft and its files for good?</span>
                <button
                  className="plain-button"
                  disabled={busy}
                  onClick={() => remove(c.contribution_id)}
                >
                  Yes, delete
                </button>
                <button
                  className="plain-button"
                  onClick={() => setConfirming("")}
                >
                  Keep draft
                </button>
              </div>
            ) : (
              <div className="tk-actions">
                {(active || c.status !== "draft") && (
                  <button
                    className="plain-button"
                    disabled={busy}
                    onClick={() => show(c.contribution_id)}
                  >
                    {c.status === "draft" ? "Continue" : "View"}
                  </button>
                )}
                {c.status === "draft" && (
                  <button
                    className="plain-button"
                    onClick={() => setConfirming(c.contribution_id)}
                  >
                    Delete draft
                  </button>
                )}
              </div>
            )}
          </li>
        ))}
      </ul>
      <FormError>{error}</FormError>
      {active &&
        (starting ? (
          <StartForm
            profile={profile}
            options={options}
            open={open}
            cancel={() => setStarting(false)}
          />
        ) : (
          <button className="market-trigger" onClick={() => setStarting(true)}>
            Add knowledge
          </button>
        ))}
    </Section>
  );
}
