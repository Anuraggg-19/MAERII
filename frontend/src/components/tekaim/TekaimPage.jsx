import React, { useEffect, useState } from "react";
import { tekaimRequest } from "../../services/api";
import { Empty, ErrorBox, Loading } from "../common";
import Accounts, { PasswordForm } from "./Accounts";
import Contributions from "./Contributions";
import Feedback from "./Feedback";
import { Field, FormError, useSubmit } from "./fields";
import { ConsentForm, EditForm, RegisterForm } from "./ProfileForms";
import Questionnaire from "./Questionnaire";
import { flushDraft } from "./useDraft";
import ContributionView from "./ContributionView";
import Reviews from "./Reviews";
import ProfileView, {
  ConsentBadge,
  SampleBadge,
  profileName,
} from "./ProfileView";

function Login({ done }) {
  const [form, setForm] = useState({ username: "", password: "" });
  const { busy, error, submit } = useSubmit();
  const bind = (key) => ({
    value: form[key],
    required: true,
    onChange: (e) => setForm({ ...form, [key]: e.target.value }),
  });
  return (
    <form
      className="section-card tk-card tk-narrow"
      onSubmit={(e) => {
        e.preventDefault();
        submit(async () =>
          done((await tekaimRequest("login", { body: form })).user),
        );
      }}
    >
      <h2>Expert Knowledge</h2>
      <p>
        Log in to share or review knowledge from people who work with forest
        produce.
      </p>
      <Field label="Username">
        <input
          {...bind("username")}
          autoComplete="username"
          autoCapitalize="none"
        />
      </Field>
      <Field label="Password">
        <input
          {...bind("password")}
          type="password"
          autoComplete="current-password"
        />
      </Field>
      <FormError>{error}</FormError>
      <button className="market-trigger" disabled={busy}>
        {busy ? "Logging in…" : "Log in"}
      </button>
    </form>
  );
}

function Profiles({ user, options }) {
  const [profiles, setProfiles] = useState(null);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState(null);
  const [mode, setMode] = useState("view");
  const [contribution, setContribution] = useState(null);
  const expert = user.role === "expert";
  const canRegister = expert || user.role === "coordinator";
  async function load() {
    setError("");
    try {
      setProfiles((await tekaimRequest("profiles")).profiles);
    } catch (e) {
      setError(e.message);
    }
  }
  useEffect(() => {
    load();
  }, []);
  function saved(profile) {
    setProfiles((old) => [
      profile,
      ...old.filter((p) => p.profile_id !== profile.profile_id),
    ]);
    setSelected(profile.profile_id);
    setMode("view");
  }
  if (error) return <ErrorBox message={error} retry={load} />;
  if (!profiles) return <Loading>Loading profiles…</Loading>;
  const profile = expert
    ? profiles[0]
    : profiles.find((p) => p.profile_id === selected);
  const back = () => setMode("view");
  if (mode === "register" || (expert && !profile))
    return (
      <RegisterForm
        role={user.role}
        options={options}
        done={saved}
        cancel={expert ? null : back}
      />
    );
  if (profile && mode === "edit")
    return (
      <EditForm
        profile={profile}
        options={options}
        done={saved}
        cancel={back}
      />
    );
  if (profile && mode === "consent")
    return (
      <ConsentForm
        profile={profile}
        role={user.role}
        options={options}
        done={saved}
        cancel={back}
      />
    );
  if (profile && contribution && contribution.status !== "draft")
    return (
      <ContributionView
        key={contribution.contribution_id}
        contribution={contribution}
        options={options}
        active={profile.consent.status === "given"}
        open={setContribution}
        close={() => setContribution(null)}
      />
    );
  if (profile && contribution)
    return (
      <Questionnaire
        key={contribution.contribution_id + contribution.revision}
        contribution={contribution}
        options={options}
        own={expert}
        close={() => setContribution(null)}
        reload={async () => {
          try {
            const id = contribution.contribution_id;
            const result = await tekaimRequest("contributions/" + id);
            setContribution(result.contribution);
          } catch (e) {
            setContribution(null);
            setError(e.message);
          }
        }}
      />
    );
  if (profile)
    return (
      <>
        {!expert && (
          <button className="plain-button" onClick={() => setSelected(null)}>
            ← All experts
          </button>
        )}
        <ProfileView
          profile={profile}
          options={options}
          onChange={saved}
          onEdit={setMode}
        />
        {profile.can_edit && (
          <Contributions
            profile={profile}
            options={options}
            open={setContribution}
          />
        )}
      </>
    );
  return (
    <>
      <div className="tk-heading">
        <h2>Experts</h2>
        {canRegister && (
          <button
            className="market-trigger"
            onClick={() => setMode("register")}
          >
            Register an expert
          </button>
        )}
      </div>
      {!profiles.length && (
        <Empty title="No experts registered yet">
          {canRegister
            ? "Register the first person whose knowledge you want to record."
            : "Profiles appear here once experts or coordinators add them."}
        </Empty>
      )}
      <ul className="tk-list">
        {profiles.map((p) => (
          <li key={p.profile_id}>
            <button
              className="section-card tk-list-button"
              onClick={() => setSelected(p.profile_id)}
            >
              <span>
                <strong>{profileName(p)}</strong>
                <span className="tk-hint">
                  {[p.district, p.state].filter(Boolean).join(", ")}
                  {p.materials.length ? " · " + p.materials.join(", ") : ""}
                </span>
              </span>
              <SampleBadge show={p.sample} />
              <ConsentBadge consent={p.consent} />
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}

const TABS = {
  expert: [
    ["experts", "My knowledge"],
    ["feedback", "Feedback"],
  ],
  coordinator: [
    ["experts", "Experts"],
    ["feedback", "Feedback"],
  ],
  reviewer: [
    ["reviews", "Reviews"],
    ["feedback", "Feedback"],
    ["experts", "Experts"],
  ],
  admin: [
    ["experts", "Experts"],
    ["accounts", "Accounts"],
  ],
};
const home = (user) => (user.role === "reviewer" ? "reviews" : "experts");

export default function TekaimPage() {
  const [user, setUser] = useState(undefined);
  const [options, setOptions] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [tab, setTab] = useState("experts");
  const [account, setAccount] = useState("");
  async function start(loggedIn) {
    setError("");
    try {
      const current = loggedIn || (await tekaimRequest("me")).user;
      setOptions(await tekaimRequest("options"));
      setNotice("");
      setTab(home(current));
      setUser(current);
    } catch (e) {
      if (e.status === 401) setUser(null);
      else setError(e.message);
    }
  }
  useEffect(() => {
    start();
  }, []);
  async function go(id) {
    // Leaving an open questionnaire must not lose its latest answers.
    if (!(await flushDraft())) return;
    setAccount("");
    setTab(id);
  }
  async function logout() {
    if (!(await flushDraft())) {
      setNotice(
        "Your latest answers are not saved, so you are still logged in.",
      );
      return;
    }
    try {
      await tekaimRequest("logout", { method: "POST" });
      setUser(null);
    } catch (e) {
      setNotice("Could not log out: " + e.message);
    }
  }
  if (error) return <ErrorBox message={error} retry={() => start()} />;
  if (user === undefined) return <Loading />;
  if (!user) return <Login done={start} />;
  return (
    <div className="tk-page">
      <div className="tk-bar">
        <span>
          Logged in as <strong>{user.display_name}</strong>
        </span>
        <div className="tk-actions">
          {TABS[user.role].map(([id, label]) => (
            <button
              key={id}
              className="plain-button"
              aria-pressed={tab === id}
              onClick={() => go(id)}
            >
              {label}
            </button>
          ))}
          <button className="plain-button" onClick={() => go("password")}>
            Change password
          </button>
          <button className="plain-button" onClick={logout}>
            Log out
          </button>
        </div>
      </div>
      {notice && <p role="status">{notice}</p>}
      {tab === "password" ? (
        <PasswordForm
          done={(message) => {
            setNotice(message);
            setTab(home(user));
          }}
        />
      ) : tab === "reviews" ? (
        <Reviews key={account} options={options} first={account} />
      ) : tab === "feedback" ? (
        <Feedback
          user={user}
          openAccount={(id) => {
            setAccount(id);
            setTab("reviews");
          }}
        />
      ) : tab === "accounts" ? (
        <Accounts me={user} />
      ) : (
        <Profiles key={user.user_id} user={user} options={options} />
      )}
    </div>
  );
}
