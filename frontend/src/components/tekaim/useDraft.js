import { useEffect, useRef, useState } from "react";
import { tekaimRequest } from "../../services/api";
import * as vault from "../../services/vault";
import { fromServer } from "../../utils/offline";

// The open draft registers here so logging out can save it first.
let openDraft = null;
export const flushDraft = () => (openDraft ? openDraft() : true);

const DELAY = 1500;

// Saves to the server. Without a connection, an unlocked offline store keeps the answers.
export function onlineSaver(contribution, person, questionnaireVersion) {
  const id = contribution.contribution_id;
  let kept = false;
  return async (draft, revision, operation) => {
    let result;
    try {
      result = await tekaimRequest("contributions/" + id, {
        method: "PUT",
        body: { revision, operation_id: operation, ...draft },
      });
    } catch (error) {
      if (error.status || !vault.isUnlocked()) throw error;
      const copy = await vault.get(id);
      if (copy && !kept) throw error; // a separate copy with its own changes
      await vault.put({
        ...fromServer(contribution, person, questionnaireVersion),
        ...draft,
        revision,
        edit_id: operation,
      });
      kept = true;
      return { revision, status: "waiting" };
    }
    if (kept) await vault.remove(id);
    kept = false;
    return { revision: result.contribution.revision, status: "saved" };
  };
}

// Saves shortly after typing stops. Saves run one at a time, and a failed
// save keeps the answers on screen so it can be tried again.
export function useDraft(contribution, saver, initial = "saved") {
  const [draft, setDraft] = useState({
    answers: contribution.answers,
    restricted_sections: contribution.restricted_sections,
  });
  const [status, setStatus] = useState(initial);
  const [error, setError] = useState("");
  const latest = useRef(draft);
  const revision = useRef(contribution.revision);
  const operation = useRef(null);
  const dirty = useRef(false);
  const waiting = useRef(false);
  const conflict = useRef(false);
  const queue = useRef(Promise.resolve(true));
  const timer = useRef(null);

  async function send() {
    if (!(dirty.current || waiting.current) || conflict.current) return true;
    dirty.current = false;
    setStatus("saving");
    try {
      const result = await saver(
        latest.current,
        revision.current,
        operation.current,
      );
      revision.current = result.revision;
      waiting.current = result.status === "waiting";
      setError("");
      setStatus(dirty.current ? "unsaved" : result.status);
      return true;
    } catch (e) {
      dirty.current = true;
      conflict.current = e.status === 409;
      setError(e.message);
      setStatus(conflict.current ? "conflict" : "error");
      return false;
    }
  }
  function save() {
    clearTimeout(timer.current);
    queue.current = queue.current.then(send);
    return queue.current;
  }
  function change(next) {
    latest.current = { ...latest.current, ...next };
    // Names this exact set of answers, so sending it twice is recognised.
    operation.current = window.crypto?.randomUUID?.() || null;
    dirty.current = true;
    setDraft(latest.current);
    if (conflict.current) return;
    setStatus("unsaved");
    clearTimeout(timer.current);
    timer.current = setTimeout(save, DELAY);
  }
  useEffect(() => {
    openDraft = save;
    const warn = (event) => {
      if (dirty.current) event.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => {
      window.removeEventListener("beforeunload", warn);
      if (openDraft === save) openDraft = null;
      save();
    };
  }, []);
  return {
    draft,
    change,
    save,
    status,
    error,
    revision: () => revision.current,
  };
}
