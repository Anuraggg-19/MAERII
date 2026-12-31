import { useEffect, useRef, useState } from "react";
import { tekaimRequest } from "../../services/api";

// The open draft registers here so logging out can save it first.
let openDraft = null;
export const flushDraft = () => (openDraft ? openDraft() : true);

const DELAY = 1500;

// Saves shortly after typing stops. Saves run one at a time, and a failed
// save keeps the answers on screen so it can be tried again.
export function useDraft(contribution) {
  const [draft, setDraft] = useState({
    answers: contribution.answers,
    restricted_sections: contribution.restricted_sections,
  });
  const [status, setStatus] = useState("saved");
  const [error, setError] = useState("");
  const latest = useRef(draft);
  const revision = useRef(contribution.revision);
  const dirty = useRef(false);
  const conflict = useRef(false);
  const queue = useRef(Promise.resolve(true));
  const timer = useRef(null);

  async function send() {
    if (!dirty.current || conflict.current) return true;
    dirty.current = false;
    setStatus("saving");
    try {
      const result = await tekaimRequest(
        "contributions/" + contribution.contribution_id,
        {
          method: "PUT",
          body: { revision: revision.current, ...latest.current },
        },
      );
      revision.current = result.contribution.revision;
      setError("");
      setStatus(dirty.current ? "unsaved" : "saved");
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
