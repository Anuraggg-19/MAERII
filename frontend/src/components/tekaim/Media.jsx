import React, { useRef, useState } from "react";
import { tekaimRequest, uploadMedia } from "../../services/api";
import { fileProblem, formatSize } from "../../utils/tekaim";
import { Choices, Field, FormError, useSubmit } from "./fields";

const blank = { stage: "", caption: "", private: false, people_agreed: false };
const ACCEPT =
  "image/jpeg,image/png,image/webp,video/mp4,video/quicktime,video/webm,audio/*,application/pdf";

export function Preview({ item, name }) {
  const src = "/api/tekaim/media/" + item.media_id;
  if (item.kind === "photo") return <img src={src} alt={name} loading="lazy" />;
  if (item.kind === "video")
    return (
      <video
        src={src}
        controls
        preload="metadata"
        playsInline
        aria-label={name}
      />
    );
  if (item.kind === "audio")
    return <audio src={src} controls preload="metadata" aria-label={name} />;
  return (
    <a className="plain-button" href={src} download>
      Download PDF
    </a>
  );
}

// Where files go. An offline interview passes a store that keeps them on the device.
const serverStore = (id) => ({
  Preview,
  add: async (file, form, onProgress) =>
    (await uploadMedia(id, file, form, onProgress)).media,
  setPrivate: async (item, value) =>
    (
      await tekaimRequest("media/" + item.media_id, {
        method: "PATCH",
        body: { private: value },
      })
    ).media,
  remove: (item) =>
    tekaimRequest("media/" + item.media_id, { method: "DELETE" }),
});

export default function Media({
  contribution,
  media,
  setMedia,
  settings,
  store = serverStore(contribution.contribution_id),
}) {
  const [file, setFile] = useState(null);
  const [form, setForm] = useState(blank);
  const [progress, setProgress] = useState(null);
  const [confirming, setConfirming] = useState("");
  const [notice, setNotice] = useState("");
  const input = useRef(null);
  const { busy, error, setError, submit } = useSubmit();
  const { limits, stages } = settings;
  const set = (key) => (value) => setForm({ ...form, [key]: value });

  function choose(event) {
    const chosen = event.target.files[0] || null;
    const problem = chosen && fileProblem(chosen, media, limits);
    setNotice("");
    setError(problem || "");
    setFile(problem ? null : chosen);
    if (problem) event.target.value = "";
  }
  function add() {
    if (!file) return setError("Choose a file first.");
    if (!form.stage) return setError("Choose what the file shows.");
    if (!form.people_agreed)
      return setError(
        "Confirm that everyone who can be recognised has agreed.",
      );
    submit(async () => {
      setProgress(0);
      try {
        const added = await store.add(file, form, setProgress);
        setMedia((old) => [...old, added]);
        setNotice("File added.");
        setFile(null);
        setForm(blank);
        input.current.value = "";
      } finally {
        setProgress(null);
      }
    });
  }
  const togglePrivate = (item) =>
    submit(async () => {
      const changed = await store.setPrivate(item, !item.private);
      setMedia((old) =>
        old.map((m) => (m.media_id === item.media_id ? changed : m)),
      );
    });
  const remove = (item) =>
    submit(async () => {
      await store.remove(item);
      setMedia((old) => old.filter((m) => m.media_id !== item.media_id));
      setConfirming("");
      setNotice("File deleted.");
    });

  return (
    <>
      <p className="tk-hint">
        Up to {limits.photo.max_count} photos (
        {formatSize(limits.photo.max_bytes)} each), {limits.video.max_count}{" "}
        video ({formatSize(limits.video.max_bytes)}) and{" "}
        {limits.audio.max_count} audio recordings or PDFs (
        {formatSize(limits.audio.max_bytes)} each). A face or voice can identify
        someone who asked to stay anonymous.
      </p>
      <ul className="tk-media">
        {media.map((item, index) => {
          const name =
            item.caption || `${stages[item.stage]} (file ${index + 1})`;
          if (item.on_server)
            return (
              <li key={item.media_id}>
                <strong>{name}</strong>
                <p className="tk-hint">Already sent to MAERII</p>
              </li>
            );
          return (
            <li key={item.media_id}>
              <store.Preview item={item} name={name} />
              <div>
                <strong>{name}</strong>
                <p className="tk-hint">
                  {stages[item.stage]} · {formatSize(item.size)}
                </p>
                <label className="tk-choice">
                  <input
                    type="checkbox"
                    checked={item.private}
                    disabled={busy}
                    onChange={() => togglePrivate(item)}
                  />
                  <span>Keep this file private</span>
                </label>
                {confirming === item.media_id ? (
                  <div className="tk-actions" role="alert">
                    <button
                      type="button"
                      className="plain-button"
                      disabled={busy}
                      onClick={() => remove(item)}
                    >
                      Yes, delete file
                    </button>
                    <button
                      type="button"
                      className="plain-button"
                      onClick={() => setConfirming("")}
                    >
                      Keep file
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    className="plain-button"
                    onClick={() => setConfirming(item.media_id)}
                  >
                    Delete file
                  </button>
                )}
              </div>
            </li>
          );
        })}
      </ul>
      <fieldset className="tk-group" disabled={busy}>
        <legend>Add a file</legend>
        <Field
          label="File"
          hint="Hidden location data is removed from photos and from MP4, MOV and M4A recordings."
        >
          <input ref={input} type="file" accept={ACCEPT} onChange={choose} />
        </Field>
        <Choices
          legend="What does it show?"
          name="stage"
          options={stages}
          value={form.stage}
          onChange={set("stage")}
        />
        <Field label="Short description (optional)">
          <input
            maxLength="300"
            autoComplete="off"
            value={form.caption}
            onChange={(e) => set("caption")(e.target.value)}
          />
        </Field>
        <label className="tk-choice">
          <input
            type="checkbox"
            checked={form.people_agreed}
            onChange={(e) => set("people_agreed")(e.target.checked)}
          />
          <span>
            Everyone who can be seen or heard has agreed, or nobody can be
            recognised.
          </span>
        </label>
        <label className="tk-choice">
          <input
            type="checkbox"
            checked={form.private}
            onChange={(e) => set("private")(e.target.checked)}
          />
          <span>Private: only the MAERII team may see this file.</span>
        </label>
        <button type="button" className="market-trigger" onClick={add}>
          {progress !== null
            ? `Uploading ${progress}%`
            : store.label || "Upload file"}
        </button>
      </fieldset>
      {progress !== null && (
        <progress max="100" value={progress} aria-label="Upload progress" />
      )}
      <p role="status">{notice}</p>
      <FormError>{error}</FormError>
    </>
  );
}
