import React, { useId, useState } from "react";
import { toggle } from "../../utils/tekaim";

export function Field({ label, hint, children }) {
  const id = useId();
  return (
    <div className="tk-field">
      <label htmlFor={id}>{label}</label>
      {React.cloneElement(children, {
        id,
        className: "search-input",
        "aria-describedby": hint ? id + "-hint" : undefined,
      })}
      {hint && (
        <p className="tk-hint" id={id + "-hint"}>
          {hint}
        </p>
      )}
    </div>
  );
}
export function Select({ options, placeholder = "Choose…", ...props }) {
  return (
    <select {...props}>
      <option value="">{placeholder}</option>
      {options.map((x) => (
        <option key={x}>{x}</option>
      ))}
    </select>
  );
}
export function Choices({ legend, name, options, value, onChange, multiple }) {
  return (
    <fieldset className="tk-field">
      <legend>{legend}</legend>
      {Object.entries(options).map(([key, label]) => (
        <label className="tk-choice" key={key}>
          <input
            type={multiple ? "checkbox" : "radio"}
            name={name}
            checked={multiple ? value.includes(key) : value === key}
            onChange={() => onChange(multiple ? toggle(value, key) : key)}
          />
          <span>{label}</span>
        </label>
      ))}
    </fieldset>
  );
}
export function MaterialPicker({ materials, value, onChange }) {
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const shown = materials.filter(
    (m) => value.includes(m.mfp_id) || m.name.toLowerCase().includes(q),
  );
  return (
    <fieldset className="tk-field">
      <legend>Materials they know about ({value.length} chosen)</legend>
      <input
        className="search-input"
        type="search"
        aria-label="Filter materials"
        placeholder="Type to filter, for example Mahua"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
      />
      <div className="tk-scroll">
        {shown.map((m) => (
          <label className="tk-choice" key={m.mfp_id}>
            <input
              type="checkbox"
              checked={value.includes(m.mfp_id)}
              onChange={() => onChange(toggle(value, m.mfp_id))}
            />
            <span>{m.name}</span>
          </label>
        ))}
        {!shown.length && <p className="tk-hint">No matching materials.</p>}
      </div>
    </fieldset>
  );
}
// Shared submit state: blocks double clicks and shows the server's message.
export function useSubmit() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(action) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, setError, submit };
}
export function FormError({ children }) {
  return children ? (
    <p className="tk-error" role="alert">
      {children}
    </p>
  ) : null;
}
