import React, { useEffect, useState } from "react";
import { tekaimRequest } from "../../services/api";
import { Loading } from "../common";
import { Field, FormError, useSubmit } from "./fields";

const roles = {
  expert: "Expert",
  coordinator: "Field coordinator",
  reviewer: "Reviewer",
  admin: "Administrator",
};
const blank = { username: "", display_name: "", role: "expert", password: "" };

export function PasswordForm({ done }) {
  const [form, setForm] = useState({ current_password: "", new_password: "" });
  const { busy, error, submit } = useSubmit();
  const bind = (key) => ({
    type: "password",
    required: true,
    value: form[key],
    onChange: (e) => setForm({ ...form, [key]: e.target.value }),
  });
  return (
    <form
      className="section-card tk-card tk-narrow"
      onSubmit={(e) => {
        e.preventDefault();
        submit(async () => {
          await tekaimRequest("me/password", { body: form });
          done("Password changed.");
        });
      }}
    >
      <h3>Change password</h3>
      <Field label="Current password">
        <input {...bind("current_password")} autoComplete="current-password" />
      </Field>
      <Field label="New password" hint="At least 10 characters.">
        <input
          {...bind("new_password")}
          minLength="10"
          autoComplete="new-password"
        />
      </Field>
      <FormError>{error}</FormError>
      <div className="tk-actions">
        <button className="market-trigger" disabled={busy}>
          Save password
        </button>
        <button type="button" className="plain-button" onClick={() => done("")}>
          Cancel
        </button>
      </div>
    </form>
  );
}

export default function Accounts({ me }) {
  const [users, setUsers] = useState(null);
  const [form, setForm] = useState(blank);
  const [message, setMessage] = useState("");
  const [reset, setReset] = useState({ username: "", password: "" });
  const { busy, error, submit } = useSubmit();
  const load = async () => setUsers((await tekaimRequest("users")).users);
  useEffect(() => {
    submit(load);
  }, []);
  const bind = (key) => ({
    value: form[key],
    required: true,
    autoComplete: key === "password" ? "new-password" : "off",
    onChange: (e) => setForm({ ...form, [key]: e.target.value }),
  });
  function change(username, body, text) {
    submit(async () => {
      await tekaimRequest("users/" + encodeURIComponent(username), {
        method: "PATCH",
        body,
      });
      setReset({ username: "", password: "" });
      setMessage(text);
      await load();
    });
  }
  return (
    <>
      <h2>Accounts</h2>
      <form
        className="section-card tk-card"
        onSubmit={(e) => {
          e.preventDefault();
          submit(async () => {
            await tekaimRequest("users", { body: form });
            setMessage(`Account “${form.username}” created.`);
            setForm(blank);
            await load();
          });
        }}
      >
        <h3>Add an account</h3>
        <div className="tk-row">
          <Field label="Username">
            <input {...bind("username")} />
          </Field>
          <Field label="Display name">
            <input {...bind("display_name")} />
          </Field>
          <Field label="Role">
            <select {...bind("role")}>
              {Object.entries(roles).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </Field>
          <Field
            label="Starting password"
            hint="At least 10 characters. Ask them to change it."
          >
            <input {...bind("password")} type="password" minLength="10" />
          </Field>
        </div>
        <button className="market-trigger" disabled={busy}>
          Create account
        </button>
      </form>
      <FormError>{error}</FormError>
      <p role="status">{message}</p>
      {!users && !error && <Loading>Loading accounts…</Loading>}
      <ul className="tk-list">
        {(users || []).map((user) => (
          <li className="section-card" key={user.username}>
            <div className="tk-heading">
              <div>
                <strong>{user.display_name}</strong>
                <div className="tk-hint">
                  {user.username} · {roles[user.role]}
                  {!user.active && " · Switched off"}
                </div>
              </div>
              {user.username !== me.username && (
                <div className="tk-actions">
                  <button
                    className="plain-button"
                    disabled={busy}
                    onClick={() =>
                      change(
                        user.username,
                        { active: !user.active },
                        `Account “${user.username}” switched ${user.active ? "off" : "on"}.`,
                      )
                    }
                  >
                    {user.active ? "Switch off" : "Switch on"}
                  </button>
                  <button
                    className="plain-button"
                    onClick={() =>
                      setReset({ username: user.username, password: "" })
                    }
                  >
                    Reset password
                  </button>
                </div>
              )}
            </div>
            {reset.username === user.username && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  change(
                    user.username,
                    { password: reset.password },
                    `Password reset for “${user.username}”.`,
                  );
                }}
              >
                <Field label={"New password for " + user.username}>
                  <input
                    type="password"
                    required
                    minLength="10"
                    autoComplete="new-password"
                    value={reset.password}
                    onChange={(e) =>
                      setReset({ ...reset, password: e.target.value })
                    }
                  />
                </Field>
                <button className="plain-button" disabled={busy}>
                  Save new password
                </button>
              </form>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}
