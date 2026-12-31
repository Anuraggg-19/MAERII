import React, { useEffect, useState } from "react";
import { tekaimRequest, uploadMedia } from "../../services/api";
import * as vault from "../../services/vault";
import {
  KEEP_DAYS,
  answerText,
  asSeparateDraft,
  buildSections,
  differences,
  edited,
  isOld,
  needsSending,
  newInterview,
  orphans,
  sendAll,
} from "../../utils/offline";
import { fileKind, profileProblem } from "../../utils/tekaim";
import { Loading, Section } from "../common";
import { SideBySide } from "./Corrections";
import { StartForm } from "./Contributions";
import { Choices, Field, FormError, useSubmit } from "./fields";
import { ConsentForm, RegisterForm } from "./ProfileForms";
import Questionnaire from "./Questionnaire";

const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
export const waitingText = (n) =>
  `${plural(n, "interview")} ${n === 1 ? "is" : "are"} stored only on this device`;

// ── Preparing and unlocking ─────────────────────────────────────────────────

function Prepare() {
  const [form, setForm] = useState({ passcode: "", again: "", mine: false });
  const [step, setStep] = useState("");
  const { busy, error, setError, submit } = useSubmit();
  if (!vault.isSupported())
    return (
      <Section title="Offline interviews">
        <p>
          This browser cannot protect interviews on this device. Use an
          up-to-date browser and open MAERII through a secure (https) address.
        </p>
      </Section>
    );
  const bind = (key) => ({
    type: "password",
    autoComplete: "new-password",
    value: form[key],
    onChange: (e) => setForm({ ...form, [key]: e.target.value }),
  });
  function prepare(event) {
    event.preventDefault();
    if (!form.mine)
      return setError("Offline interviews are only for your own device.");
    if (form.passcode.length < vault.MIN_PASSCODE)
      return setError(
        `The passcode needs at least ${vault.MIN_PASSCODE} characters.`,
      );
    if (form.passcode !== form.again)
      return setError("The two passcodes are not the same.");
    submit(async () => {
      try {
        setStep("Saving the forms on this device…");
        const kit = await tekaimRequest("offline/kit");
        await vault.installShell();
        await navigator.storage?.persist?.();
        await vault.prepare(form.passcode, kit);
      } finally {
        setStep("");
      }
    });
  }
  return (
    <form className="section-card tk-card" onSubmit={prepare}>
      <h2>Prepare this device for offline interviews</h2>
      <p>
        Do this once while you have internet. You can then record interviews in
        places without a connection and send them later.
      </p>
      <ul className="tk-statement">
        <li>
          Interviews are encrypted with a passcode that only you know. MAERII
          cannot recover it: without it, unsent interviews are lost.
        </li>
        <li>An interview is removed from this device once MAERII has it.</li>
        <li>
          Send interviews within {KEEP_DAYS} days. Clearing the browser’s data
          deletes them.
        </li>
        <li>If this device is lost, tell your coordinator or administrator.</li>
      </ul>
      <Field
        label="Device passcode"
        hint={`At least ${vault.MIN_PASSCODE} characters. Do not use your MAERII password.`}
      >
        <input {...bind("passcode")} />
      </Field>
      <Field label="Device passcode again">
        <input {...bind("again")} />
      </Field>
      <label className="tk-choice tk-agree">
        <input
          type="checkbox"
          checked={form.mine}
          onChange={(e) => setForm({ ...form, mine: e.target.checked })}
        />
        <span>This is my own device. I do not share it with anyone.</span>
      </label>
      <FormError>{error}</FormError>
      <button className="market-trigger" disabled={busy}>
        {busy ? step || "Please wait…" : "Prepare this device"}
      </button>
    </form>
  );
}

function RemoveAll({ count, label }) {
  const [asking, setAsking] = useState(false);
  const { busy, error, submit } = useSubmit();
  if (!asking)
    return (
      <button
        type="button"
        className="plain-button"
        onClick={() => setAsking(true)}
      >
        {label}
      </button>
    );
  return (
    <div className="tk-error" role="alert">
      <p>
        {count
          ? `${waitingText(count)}. Removing offline use deletes ${count === 1 ? "it" : "them"} for good.`
          : "Nothing is waiting. You will need to prepare this device again to work offline."}
      </p>
      <div className="tk-actions">
        <button
          type="button"
          className="plain-button"
          disabled={busy}
          onClick={() =>
            submit(async () => {
              await vault.destroy();
              await vault.removeShell();
            })
          }
        >
          {count ? "Delete for good" : "Remove offline use"}
        </button>
        <button
          type="button"
          className="plain-button"
          onClick={() => setAsking(false)}
        >
          Keep
        </button>
      </div>
      <FormError>{error}</FormError>
    </div>
  );
}

function Unlock({ count }) {
  const [passcode, setPasscode] = useState("");
  const { busy, error, submit } = useSubmit();
  return (
    <form
      className="section-card tk-card tk-narrow"
      onSubmit={(e) => {
        e.preventDefault();
        submit(() => vault.unlock(passcode));
      }}
    >
      <h2>Unlock offline interviews</h2>
      {count > 0 && <p>{waitingText(count)}.</p>}
      <Field label="Device passcode">
        <input
          type="password"
          required
          autoComplete="off"
          value={passcode}
          onChange={(e) => setPasscode(e.target.value)}
        />
      </Field>
      <FormError>{error}</FormError>
      <div className="tk-actions">
        <button className="market-trigger" disabled={busy}>
          {busy ? "Unlocking…" : "Unlock"}
        </button>
        <RemoveAll count={count} label="Forgot the passcode?" />
      </div>
    </form>
  );
}

// ── Recording ───────────────────────────────────────────────────────────────

function DevicePreview({ item, name }) {
  const [src, setSrc] = useState("");
  useEffect(() => {
    if (item.kind !== "photo") return undefined;
    let url = "";
    let gone = false;
    vault.getFile({ id: item.media_id, type: item.type }).then(
      (blob) => {
        if (gone) return;
        url = URL.createObjectURL(blob);
        setSrc(url);
      },
      () => {},
    );
    return () => {
      gone = true;
      URL.revokeObjectURL(url);
    };
  }, [item.media_id]);
  if (src) return <img src={src} alt={name} />;
  return <p className="tk-hint">Stored on this device: {item.name}</p>;
}

const asMedia = (file) => ({ ...file, media_id: file.id });

// Same steps as the server's store, but encrypted on this device.
const deviceFiles = (id) => ({
  label: "Add file",
  Preview: DevicePreview,
  async add(blob, form) {
    if (!(await vault.hasRoom(blob.size))) throw new vault.DeviceFull();
    const hash = await vault.digest(blob);
    const file = {
      ...form,
      id: crypto.randomUUID(),
      name: blob.name,
      type: blob.type,
      kind: fileKind(blob),
      size: blob.size,
      hash,
    };
    await vault.update(
      id,
      (old) => {
        if (old.files.some((f) => f.hash === hash))
          throw new Error("This file was already added.");
        return edited({ files: [...old.files, file], problem: null });
      },
      { id: file.id, blob },
    );
    return asMedia(file);
  },
  async setPrivate(item, value) {
    const next = await vault.update(id, (old) => ({
      files: old.files.map((f) =>
        f.id === item.media_id ? { ...f, private: value } : f,
      ),
      problem: null,
    }));
    return asMedia(next.files.find((f) => f.id === item.media_id));
  },
  remove: (item) =>
    vault.update(id, (old) => ({
      files: old.files.filter((f) => f.id !== item.media_id),
      problem: null,
    })),
});

function Interview({ interview, kit, close }) {
  const { id } = interview;
  const device = {
    save: async (draft, revision) => {
      await vault.update(id, () => edited({ ...draft, problem: null }));
      return { revision, status: "device" };
    },
    files: deviceFiles(id),
    finish: (
      <>
        <p>
          This interview stays on this device until there is internet. MAERII
          then receives it as a draft.
        </p>
        <p className="tk-hint">
          Nothing is submitted for review by itself. After sending, open the
          draft online, read the answers back to the contributor, and submit it.
        </p>
      </>
    ),
  };
  return (
    <Questionnaire
      contribution={{
        ...interview,
        contribution_id: id,
        media: [
          ...interview.server_media.map((m) => ({ ...m, on_server: true })),
          ...interview.files.map(asMedia),
        ],
      }}
      options={kit.options}
      device={device}
      close={close}
    />
  );
}

function NewInterview({ kit, items, open, cancel }) {
  const { role } = kit.user;
  const own = role === "expert";
  // People known to the server, and people registered on this device but not sent yet.
  const people = [
    ...kit.profiles.map((p) => ({ ...p, person: p.name })),
    ...items
      .filter((i) => i.profile)
      .map((i) => ({
        profile_id: i.profile_id,
        person: i.person,
        profile: i.profile,
        consent: i.consent,
        mfp_ids: i.profile.mfp_ids,
        contributor_types: i.profile.contributor_types,
      })),
  ].filter(
    (p, i, all) => all.findIndex((x) => x.profile_id === p.profile_id) === i,
  );
  const [chosen, setChosen] = useState(own ? people[0] || null : null);
  const [adding, setAdding] = useState(!people.length);
  const materials = (ids) =>
    ids.map(
      (id) =>
        kit.materials.find((m) => m.mfp_id === id)?.name || `Material ${id}`,
    );
  if (chosen)
    return (
      <Section title={chosen.person || "Unnamed contributor"}>
        <StartForm
          profile={{ ...chosen, materials: materials(chosen.mfp_ids) }}
          options={kit.options}
          cancel={cancel}
          open={open}
          create={({ mfp_id, roles }) =>
            vault.put(
              newInterview({
                kit,
                mfpId: mfp_id,
                roles,
                person: {
                  profile_id: chosen.profile_id,
                  person: chosen.person,
                  profile: chosen.profile || null,
                  consent: chosen.profile ? chosen.consent : null,
                },
              }),
            )
          }
        />
      </Section>
    );
  if (adding)
    return (
      <RegisterForm
        role={role}
        options={kit.options}
        materials={kit.materials}
        cancel={cancel}
        done={setChosen}
        create={async ({ profile, consent }) => ({
          profile_id: crypto.randomUUID(),
          person: profile.name,
          profile,
          consent: { ...consent, given_at: new Date().toISOString() },
          mfp_ids: profile.mfp_ids,
          contributor_types: profile.contributor_types,
        })}
      />
    );
  return (
    <Section title="Who is this interview with?">
      <ul className="tk-list">
        {people.map((p) => (
          <li key={p.profile_id}>
            <button className="plain-button" onClick={() => setChosen(p)}>
              {p.person || "Unnamed contributor"} ·{" "}
              {materials(p.mfp_ids).join(", ")}
            </button>
          </li>
        ))}
      </ul>
      <div className="tk-actions">
        <button className="market-trigger" onClick={() => setAdding(true)}>
          Someone new
        </button>
        <button className="plain-button" onClick={cancel}>
          Cancel
        </button>
      </div>
    </Section>
  );
}

// ── Problems that need a person ─────────────────────────────────────────────

function Problem({ item, kit, change, renew }) {
  const { kind, text, server } = item.problem;
  // An expert has one profile, which may have been made on another device.
  const known = kit.user.role === "expert" && kit.profiles[0];
  const separate = () =>
    change(() => vault.replace(item.id, asSeparateDraft(item)));
  if (kind === "conflict") {
    const found = differences(item.sections, item, server);
    return (
      <div className="tk-error" role="note">
        <p>{text} Both versions are still there. Compare them:</p>
        {found.map((d) => (
          <div key={d.label}>
            <strong>{d.label}</strong>
            <SideBySide
              items={[
                ["On this device", d.mine],
                ["On MAERII", d.theirs],
              ]}
            />
          </div>
        ))}
        {!found.length && <p>The answers are the same.</p>}
        <button className="plain-button" onClick={separate}>
          Keep both: send mine as a separate draft
        </button>
        <p className="tk-hint">
          To keep only the version on MAERII, delete this one below.
        </p>
      </div>
    );
  }
  if (kind === "questions") {
    const lost = orphans(item, kit.questionnaire);
    const sections = buildSections(kit.questionnaire, item.roles, item.mfp_id);
    const drop = new Set(lost.map((q) => q.id));
    return (
      <div className="tk-error" role="note">
        <p>{text}</p>
        {lost.length > 0 && (
          <>
            <p>These answers have no place in the new questions:</p>
            {lost.map((q) => (
              <div key={q.id}>
                <strong>{q.label}</strong>
                <p className="tk-answer">{answerText(q, item.answers[q.id])}</p>
              </div>
            ))}
          </>
        )}
        <button
          className="plain-button"
          onClick={() =>
            change(() =>
              vault.update(item.id, (old) =>
                edited({
                  sections,
                  questionnaire_version: kit.questionnaire.version,
                  answers: Object.fromEntries(
                    Object.entries(old.answers).filter(([k]) => !drop.has(k)),
                  ),
                  restricted_sections: old.restricted_sections.filter((s) =>
                    sections.some((x) => x.id === s),
                  ),
                  problem: null,
                }),
              ),
            )
          }
        >
          {lost.length
            ? "Remove these answers and continue"
            : "Continue with the new questions"}
        </button>
      </div>
    );
  }
  return (
    <div className="tk-error" role="note">
      <p>{text}</p>
      {kind === "consent" && (
        <button className="plain-button" onClick={renew}>
          Read the new consent wording
        </button>
      )}
      {kind === "gone" && (
        <button className="plain-button" onClick={separate}>
          Send it as a new draft
        </button>
      )}
      {kind === "refused" && item.consent && known && (
        <button
          className="plain-button"
          onClick={() =>
            change(() =>
              vault.update(item.id, () => ({
                profile_id: known.profile_id,
                profile: null,
                consent: null,
                problem: null,
              })),
            )
          }
        >
          Use my profile on MAERII
        </button>
      )}
      {(kind === "refused" || kind === "file") && (
        <button
          className="plain-button"
          onClick={() =>
            change(() => vault.update(item.id, () => ({ problem: null })))
          }
        >
          Try again
        </button>
      )}
    </div>
  );
}

function statusOf(item, sending) {
  if (sending === item.id) return "Sending…";
  if (item.problem)
    return item.problem.kind === "conflict"
      ? "Changed in two places"
      : "Needs attention";
  return needsSending(item)
    ? "Saved on this device, waiting to send"
    : "Saved on this device, no changes yet";
}

function Item({ item, kit, sending, busy, open, change, renew }) {
  const [asking, setAsking] = useState(false);
  return (
    <li className="section-card">
      <div className="tk-heading">
        <div>
          <strong>{item.person || "Unnamed contributor"}</strong> ·{" "}
          {item.material}
          <div className="tk-hint">
            {item.files.length > 0 && plural(item.files.length, "file") + " · "}
            last changed {new Date(item.updated_at).toLocaleString("en-IN")}
          </div>
        </div>
        <span className="tk-badge">{statusOf(item, sending)}</span>
      </div>
      {isOld(item) && (
        <p className="tk-error" role="note">
          This has been on the device for more than {KEEP_DAYS} days. Please
          send it as soon as you have internet.
        </p>
      )}
      {item.problem && (
        <Problem item={item} kit={kit} change={change} renew={renew} />
      )}
      <div className="tk-actions">
        <button className="plain-button" disabled={busy} onClick={open}>
          Open
        </button>
        {asking ? (
          <span className="tk-actions" role="alert">
            {needsSending(item)
              ? "Delete this interview for good? MAERII does not have these changes."
              : "Remove the copy from this device?"}
            <button
              className="plain-button"
              disabled={busy}
              onClick={() => change(() => vault.remove(item.id))}
            >
              Yes, delete it
            </button>
            <button className="plain-button" onClick={() => setAsking(false)}>
              Keep it
            </button>
          </span>
        ) : (
          <button
            className="plain-button"
            disabled={busy}
            onClick={() => setAsking(true)}
          >
            Delete from device
          </button>
        )}
      </div>
    </li>
  );
}

// ── The page ────────────────────────────────────────────────────────────────

// Survives a change of page, so leaving during a send cannot start a second one.
let running = null;

function Unlocked({ loggedIn, recording, login }) {
  const [kit, setKit] = useState(null);
  const [items, setItems] = useState([]);
  const [view, setView] = useState({ name: "list" });
  const [sending, setSending] = useState("");
  const [notice, setNotice] = useState("");
  const [stopped, setStopped] = useState(null);
  const { error, setError, submit } = useSubmit();
  async function load() {
    try {
      setKit(await vault.getKit());
      const found = await vault.list();
      setItems(found);
      return found;
    } catch (e) {
      if (vault.isUnlocked()) setError(e.message);
      return [];
    }
  }
  async function send(found) {
    const ids = found.filter((i) => needsSending(i) && !i.problem);
    if (!ids.length) return;
    setNotice("");
    setStopped(null);
    running ||= sendAll({
      api: tekaimRequest,
      upload: (id, blob, file) =>
        uploadMedia(id, blob, { ...file, upload_id: file.id }),
      vault,
      ids: ids.map((i) => i.id),
      progress: setSending,
    }).finally(() => {
      running = null;
    });
    setSending(ids[0].id);
    try {
      const sent = await running;
      if (sent.length)
        setNotice(
          `${plural(sent.length, "interview")} sent and removed from this device. Open the draft under ${kit?.user.role === "expert" ? "My knowledge" : "Experts"} to check and submit it.`,
        );
    } catch (e) {
      setStopped({ login: e.reason === "login", text: e.message });
    } finally {
      setSending("");
      await load();
    }
  }
  // Sends as soon as it can, but never while an interview is open.
  useEffect(() => {
    if (view.name !== "list") return undefined;
    const start = async () => {
      const found = await load();
      if (loggedIn && navigator.onLine) send(found);
    };
    start();
    window.addEventListener("online", start);
    return () => window.removeEventListener("online", start);
  }, [view.name, loggedIn]);
  const change = (action) =>
    submit(async () => {
      await action();
      await load();
    });
  if (!kit) return error ? <FormError>{error}</FormError> : <Loading />;
  const back = () => setView({ name: "list" });
  const show = async (id) => {
    const interview = await vault.get(id);
    if (interview) setView({ name: "interview", interview });
  };
  if (view.name === "interview")
    return <Interview interview={view.interview} kit={kit} close={back} />;
  if (view.name === "new")
    return (
      <NewInterview
        kit={kit}
        items={items}
        cancel={back}
        open={(interview) => setView({ name: "interview", interview })}
      />
    );
  if (view.name === "consent")
    return (
      <ConsentForm
        role={kit.user.role}
        options={kit.options}
        cancel={back}
        done={back}
        record={async (consent) => {
          const { profile, profile_id } = view.item;
          const missing = profileProblem(
            { ...profile, name: profile.name || "" },
            consent.attribution,
          );
          if (missing) throw new Error(missing);
          const given = { ...consent, given_at: new Date().toISOString() };
          // The same person may have several interviews on this device.
          for (const i of items)
            if (i.profile_id === profile_id && i.consent)
              await vault.update(i.id, () => ({
                consent: given,
                problem: null,
              }));
        }}
      />
    );
  const busy = Boolean(sending);
  const waiting = items.filter((i) => needsSending(i) && !i.problem);
  return (
    <>
      <div className="tk-heading">
        <h2>Offline interviews</h2>
        {recording && (
          <button
            className="market-trigger"
            disabled={busy}
            onClick={() => setView({ name: "new" })}
          >
            New interview
          </button>
        )}
      </div>
      {!recording && (
        <p>
          Offline interviews are switched off on MAERII. You can still send what
          is on this device.
        </p>
      )}
      <p className="tk-hint">
        Stored only on this device, encrypted, until MAERII has received them.
        The device locks itself after 15 minutes without use.
      </p>
      {notice && (
        <p className="tk-ask-note" role="status">
          {notice}
        </p>
      )}
      {stopped && (
        <div className="tk-error" role="alert">
          <p>{stopped.text}</p>
          {stopped.login && (
            <button className="plain-button" onClick={login}>
              Log in
            </button>
          )}
        </div>
      )}
      <FormError>{error}</FormError>
      {!items.length && (
        <p>Nothing is stored on this device. Everything has been sent.</p>
      )}
      <ul className="tk-list">
        {items.map((item) => (
          <Item
            key={item.id}
            item={item}
            kit={kit}
            sending={sending}
            busy={busy}
            change={change}
            open={() => show(item.id)}
            renew={() => setView({ name: "consent", item })}
          />
        ))}
      </ul>
      <div className="tk-actions">
        {waiting.length > 0 && (
          <button
            className="market-trigger"
            disabled={busy}
            onClick={() => send(items)}
          >
            {busy ? "Sending…" : "Send now"}
          </button>
        )}
        <button className="plain-button" disabled={busy} onClick={vault.lock}>
          Lock
        </button>
        <RemoveAll count={waiting.length} label="Stop using this device" />
      </div>
    </>
  );
}

// `user` is missing when the website was opened without a connection.
export default function Offline({ user, allowed, login }) {
  const [device, setDevice] = useState(undefined);
  const load = () => vault.info().then(setDevice, () => setDevice(null));
  useEffect(() => {
    load();
    return vault.onChange(load);
  }, []);
  if (device === undefined) return <Loading />;
  if (!device)
    return user && allowed ? (
      <Prepare />
    ) : (
      <p>This device is not prepared for offline interviews.</p>
    );
  if (user && device.user_id !== user.user_id)
    return (
      <Section title="Offline interviews">
        <p>
          This device was prepared by another account, and its interviews are
          locked. Offline interviews are only for a device that is not shared.
          That person must send their interviews and stop using this device
          before you can prepare it.
        </p>
      </Section>
    );
  return vault.isUnlocked() ? (
    <Unlocked
      loggedIn={Boolean(user)}
      // Once switched off, a device may still send what it has.
      recording={!user || allowed}
      login={login}
    />
  ) : (
    <Unlock count={device.count} />
  );
}
