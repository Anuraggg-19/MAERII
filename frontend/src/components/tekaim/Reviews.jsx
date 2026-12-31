import React, { useEffect, useState } from "react";
import { tekaimRequest } from "../../services/api";
import { Empty, ErrorBox, Loading, Section } from "../common";
import { Changes, ReasonForm, Versions } from "./Corrections";
import { Field, FormError, useSubmit } from "./fields";
import KnowledgeView, { History, STATUS, StatusBadge } from "./KnowledgeView";
import { SampleBadge } from "./ProfileView";
import { CheckList } from "./SubmitStep";

const place = (r) => [r.district, r.state].filter(Boolean).join(", ");
const day = (value) => new Date(value).toLocaleDateString("en-IN");

function Decision({ review, reload }) {
  const [note, setNote] = useState("");
  const { busy, error, setError, submit } = useSubmit();
  if (!review.can_decide)
    return (
      <p className="tk-hint">
        You recorded this yourself, so another reviewer must decide.
      </p>
    );
  function decide(action) {
    if (action !== "start" && action !== "verify" && !note.trim())
      return setError("Write a reason, so the contributor knows what to do.");
    submit(async () => {
      await tekaimRequest(`reviews/${review.contribution_id}/decision`, {
        body: { action, revision: review.revision, note },
      });
      reload(action);
    });
  }
  if (review.status === "submitted")
    return (
      <>
        <button
          className="market-trigger"
          disabled={busy}
          onClick={() => decide("start")}
        >
          Start review
        </button>
        <FormError>{error}</FormError>
      </>
    );
  if (["verified", "on_hold"].includes(review.status)) {
    const held = review.status === "on_hold";
    return (
      <>
        <ReasonForm
          title={held ? "This account is on hold" : "Stop using this account"}
          label={held ? "Why is it safe to use again?" : "Reason for the hold"}
          hint={
            held
              ? "It is not used in answers. The contributor sees this."
              : "New answers stop using it at once, until you put it back. The contributor sees this."
          }
          action={held ? "Put back in use" : "Put on hold"}
          send={async (reason) => {
            const action = held ? "release" : "hold";
            await tekaimRequest(`reviews/${review.contribution_id}/decision`, {
              body: { action, revision: review.revision, note: reason },
            });
            reload(action);
          }}
        />
        <ReasonForm
          title="Ask for a correction"
          label="What should the contributor check?"
          hint="Only the contributor can change their account. You review the new version."
          action="Ask the contributor"
          send={async (text) => {
            await tekaimRequest(`reviews/${review.contribution_id}/request`, {
              body: { note: text },
            });
            reload("request");
          }}
        />
      </>
    );
  }
  if (review.status !== "under_review") return null;
  return (
    <Section title="Your decision">
      <p className="tk-hint">
        Verified means a person has checked this account. It does not make it
        public: the contributor’s sharing choices still apply. Before verifying,
        check that the answers do not name people or exact places.
      </p>
      <Field
        label="Note to the contributor"
        hint="Needed when returning or rejecting."
      >
        <textarea
          rows="3"
          maxLength="2000"
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      </Field>
      <FormError>{error}</FormError>
      <div className="tk-actions">
        <button
          className="market-trigger"
          disabled={busy}
          onClick={() => decide("verify")}
        >
          Verify
        </button>
        <button
          className="plain-button"
          disabled={busy}
          onClick={() => decide("return")}
        >
          Return for changes
        </button>
        <button
          className="plain-button"
          disabled={busy}
          onClick={() => decide("reject")}
        >
          Reject
        </button>
      </div>
    </Section>
  );
}

function Review({ id, options, open, close }) {
  const [review, setReview] = useState(null);
  const [error, setError] = useState("");
  async function load() {
    setError("");
    try {
      setReview((await tekaimRequest("reviews/" + id)).review);
    } catch (e) {
      setError(e.message);
    }
  }
  useEffect(() => {
    load();
  }, [id]);
  const back = (
    <button className="plain-button" onClick={close}>
      ← All reviews
    </button>
  );
  if (error)
    return (
      <>
        {back}
        <ErrorBox message={error} retry={load} />
      </>
    );
  if (!review) return <Loading />;
  const { consent } = review.profile;
  return (
    <div className="tk-stack">
      <div>{back}</div>
      <div className="tk-heading">
        <h2>{review.material}</h2>
        <SampleBadge show={review.sample} />
        <span className="tk-badge">Version {review.version}</span>
        <StatusBadge status={review.status} />
      </div>
      <Section title="Who and where">
        <p>
          {review.contributor || "Unnamed contributor"} ·{" "}
          {review.roles.map((r) => options.contributor_types[r]).join(", ")} ·{" "}
          {place(review)}
        </p>
        <p className="tk-hint">
          May be seen by: {options.audiences[consent.audience]}. Credit:{" "}
          {options.attributions[consent.attribution]}. AI answers{" "}
          {consent.use_in_answers ? "allowed" : "not allowed"}.
        </p>
      </Section>
      {review.changes && (
        <Section title="What changed from the version before">
          <Changes changes={review.changes} />
        </Section>
      )}
      <Versions
        versions={review.versions}
        current={review.contribution_id}
        open={open}
      />
      <Section title="Automatic checks">
        {review.checks.length ? (
          <CheckList checks={review.checks} />
        ) : (
          <p>Nothing to point out.</p>
        )}
      </Section>
      <Section title="Other accounts of this material">
        {!review.related.length && <p className="tk-hint">None yet.</p>}
        {review.related.length > 0 && (
          <p className="tk-hint">
            A difference can be a valid local practice. It is not automatically
            a mistake.
          </p>
        )}
        <ul className="tk-list">
          {review.related.map((r) => (
            <li key={r.contribution_id}>
              <div className="tk-heading">
                <span>
                  {place(r)} · {STATUS[r.status]}
                  {r.same_contributor && " · Same contributor"}
                </span>
                <button
                  className="plain-button"
                  onClick={() => open(r.contribution_id)}
                >
                  Open account
                </button>
              </div>
              <ul className="tk-checks">
                {r.flags.map((f) => (
                  <li className="note" key={f.text}>
                    <strong>
                      {f.kind === "duplicate"
                        ? "Possible duplicate: "
                        : "Difference: "}
                    </strong>
                    {f.text}
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      </Section>
      <KnowledgeView item={review} stages={options.media.stages} />
      <Section title="History">
        <History events={review.events} />
      </Section>
      <Decision
        key={review.status + review.events.length}
        review={review}
        reload={(action) => (action === "return" ? close() : load())}
      />
    </div>
  );
}

const FILTERS = {
  open: ["To review", ["submitted", "under_review", "on_hold"]],
  verified: ["Verified", ["verified"]],
  rejected: ["Not approved", ["rejected"]],
};

export default function Reviews({ options, first = "" }) {
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState(first);
  const [filter, setFilter] = useState("open");
  async function load() {
    setError("");
    try {
      setItems((await tekaimRequest("reviews")).reviews);
    } catch (e) {
      setError(e.message);
    }
  }
  useEffect(() => {
    if (!selected) load();
  }, [selected]);
  if (selected)
    return (
      <Review
        key={selected}
        id={selected}
        options={options}
        open={setSelected}
        close={() => setSelected("")}
      />
    );
  if (error) return <ErrorBox message={error} retry={load} />;
  if (!items) return <Loading>Loading reviews…</Loading>;
  const inFilter = (key) =>
    items.filter((r) => FILTERS[key][1].includes(r.status));
  const shown = inFilter(filter);
  return (
    <>
      <h2>Reviews</h2>
      <div className="tk-actions tk-card">
        {Object.entries(FILTERS).map(([key, [label]]) => (
          <button
            key={key}
            className="plain-button"
            aria-pressed={filter === key}
            onClick={() => setFilter(key)}
          >
            {label} ({inFilter(key).length})
          </button>
        ))}
      </div>
      {!shown.length && (
        <Empty title="Nothing here">
          Submitted knowledge appears here when it is ready.
        </Empty>
      )}
      <ul className="tk-list">
        {shown.map((r) => (
          <li key={r.contribution_id}>
            <button
              className="section-card tk-list-button"
              onClick={() => setSelected(r.contribution_id)}
            >
              <span>
                <strong>{r.material}</strong>
                <span className="tk-hint">
                  {r.contributor || "Unnamed contributor"} · {place(r)} ·
                  submitted {day(r.submitted_at)}
                  {r.version > 1 && ` · Version ${r.version}`}
                </span>
              </span>
              <SampleBadge show={r.sample} />
              <StatusBadge status={r.status} />
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}
