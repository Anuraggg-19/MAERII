// Rules for interviews kept on a device: which questions to ask, and how to send them.
export const KEEP_DAYS = 7;
const newId = () => crypto.randomUUID();

// The same choice of questions as `build` in app/tekaim/questions.py. The server checks again.
export function buildSections(questionnaire, roles, mfpId) {
  const applies = (entry) =>
    (!entry.roles || entry.roles.some((r) => roles.includes(r))) &&
    (!entry.mfp_ids || entry.mfp_ids.includes(mfpId));
  return questionnaire.sections
    .filter(applies)
    .map(({ id, title, questions }) => ({
      id,
      title,
      questions: questions.filter(applies).map(({ roles, mfp_ids, ...q }) =>
        q.id === "plant_part"
          ? {
              ...q,
              options:
                questionnaire.material_parts[mfpId] || questionnaire.parts,
            }
          : q,
      ),
    }));
}

export function answerText(question, value) {
  if (value === null || value === undefined) return "";
  if (question.kind === "group")
    return value
      .map(
        (row, i) =>
          `${i + 1}. ` +
          question.fields
            .filter((f) => f.id in row)
            .map((f) => `${f.label}: ${answerText(f, row[f.id])}`)
            .join("; "),
      )
      .join("\n");
  return Array.isArray(value) ? value.join(", ") : String(value);
}
// Every answer that differs between this device and the server.
export function differences(sections, mine, theirs) {
  const found = [];
  for (const section of sections) {
    for (const q of section.questions) {
      const pair = [mine, theirs].map((c) => answerText(q, c.answers[q.id]));
      if (pair[0] !== pair[1])
        found.push({ label: q.label, mine: pair[0], theirs: pair[1] });
    }
    const hidden = [mine, theirs].map((c) =>
      c.restricted_sections.includes(section.id)
        ? "MAERII team only"
        : "As the consent allows",
    );
    if (hidden[0] !== hidden[1])
      found.push({
        label: `Who may see “${section.title}”`,
        mine: hidden[0],
        theirs: hidden[1],
      });
  }
  return found;
}

export function newInterview({ kit, person, mfpId, roles }) {
  const now = new Date().toISOString();
  return {
    id: newId(),
    ...person, // profile_id, person, and for a new contributor: profile and consent
    mfp_id: mfpId,
    material: kit.materials.find((m) => m.mfp_id === mfpId).name,
    roles,
    sections: buildSections(kit.questionnaire, roles, mfpId),
    questionnaire_version: kit.questionnaire.version,
    answers: {},
    restricted_sections: [],
    files: [],
    server_media: [],
    revision: 0,
    created: false,
    edit_id: newId(), // a new interview must be sent even when it is still empty
    sent_ids: [],
    problem: null,
    created_at: now,
    updated_at: now,
  };
}
// A draft that already exists on the server.
export function fromServer(contribution, person, version) {
  const now = new Date().toISOString();
  return {
    id: contribution.contribution_id,
    profile_id: contribution.profile_id,
    person,
    mfp_id: contribution.mfp_id,
    material: contribution.material,
    roles: contribution.roles,
    sections: contribution.sections,
    questionnaire_version: version,
    answers: contribution.answers,
    restricted_sections: contribution.restricted_sections,
    files: [],
    server_media: contribution.media,
    revision: contribution.revision,
    created: true,
    edit_id: null,
    sent_ids: [],
    problem: null,
    created_at: now,
    updated_at: now,
  };
}
export const edited = (change) => ({
  ...change,
  edit_id: newId(),
  updated_at: new Date().toISOString(),
});
export const needsSending = (i) => Boolean(i.edit_id) || i.files.length > 0;
export const isOld = (i, now = Date.now()) =>
  now - new Date(i.created_at) > KEEP_DAYS * 24 * 60 * 60 * 1000;
// Mine becomes a separate draft; the one on the server stays as it is.
export const asSeparateDraft = (i) => ({
  ...i,
  id: newId(),
  created: false,
  revision: 0,
  edit_id: newId(),
  sent_ids: [],
  server_media: [],
  files: i.files.map((f) => ({ ...f, id: newId() })),
  problem: null,
});
// Answers to questions that are no longer asked.
export function orphans(interview, questionnaire) {
  const asked = new Set(
    buildSections(questionnaire, interview.roles, interview.mfp_id).flatMap(
      (s) => s.questions.map((q) => q.id),
    ),
  );
  return interview.sections
    .flatMap((s) => s.questions)
    .filter((q) => q.id in interview.answers && !asked.has(q.id));
}

// Stops the whole run: no connection, or a new login is needed.
export class Stop extends Error {
  constructor(reason, message) {
    super(message);
    this.reason = reason;
  }
}
const problem = (kind, text, extra) => ({ problem: { kind, text, ...extra } });

// Sends one interview. Each step can be repeated safely: the device chose the IDs, so the
// server recognises what it already has. Returns true once everything is confirmed there.
export async function sendInterview(id, { api, upload, vault, kit }) {
  let item = await vault.get(id);
  const note = async (change) => {
    item = await vault.update(id, () => change);
  };
  const call = async (...args) => {
    try {
      return await api(...args);
    } catch (e) {
      throw classify(e);
    }
  };
  try {
    if (
      item.consent &&
      item.consent.statement_version !== kit.options.consent.version
    ) {
      await note(
        problem(
          "consent",
          "The consent wording has changed. Read the new wording with the contributor and record their choices again.",
        ),
      );
      return false;
    }
    if (item.questionnaire_version !== kit.questionnaire.version) {
      await note(
        problem(
          "questions",
          "The questions have changed since this interview was recorded.",
        ),
      );
      return false;
    }
    if (item.consent) {
      const { profile } = await call("profiles", {
        body: {
          profile_id: item.profile_id,
          profile: item.profile,
          consent: item.consent,
        },
      });
      if (profile.consent.status !== "given") {
        await note(
          problem(
            "refused",
            "Consent was withdrawn, so nothing more was sent.",
          ),
        );
        return false;
      }
      // The server has the personal details now, so the device no longer needs them.
      await note({ consent: null, profile: null });
    }
    if (!item.created) {
      await call("contributions", {
        body: {
          contribution_id: id,
          profile_id: item.profile_id,
          mfp_id: item.mfp_id,
          roles: item.roles,
        },
      });
      // Anything newer than the first version was written somewhere else.
      await note({
        created: true,
        revision: 1,
      });
    }
    const url = "contributions/" + id;
    let server = (await call(url)).contribution;
    if (server.status !== "draft") {
      await note(
        problem(
          "refused",
          "This entry was already submitted, so it can no longer be changed here.",
        ),
      );
      return false;
    }
    if (item.edit_id) {
      const arrived = server.operation_id === item.edit_id;
      const mine =
        server.revision === item.revision ||
        item.sent_ids.includes(server.operation_id);
      if (!arrived && !mine) return await conflict(server);
      if (!arrived) {
        const operation = item.edit_id;
        // Remembered first: if the reply is lost, this answer is still known to be ours.
        await note({
          sent_ids: [...item.sent_ids, operation].slice(-20),
          revision: server.revision,
        });
        try {
          await api(url, {
            method: "PUT",
            body: {
              revision: server.revision,
              operation_id: operation,
              answers: item.answers,
              restricted_sections: item.restricted_sections,
            },
          });
        } catch (e) {
          if (e.status !== 409) throw classify(e);
          return await conflict((await call(url)).contribution);
        }
      }
    }
    const there = (media) => new Set(media.map((m) => m.upload_id));
    let done = there(server.media);
    for (const file of item.files) {
      if (done.has(file.id)) continue;
      try {
        await upload(id, await vault.getFile(file), file);
      } catch (e) {
        const known = classify(e);
        if (known instanceof Stop) throw known;
        await note(
          problem("file", `“${file.name}” was refused: ${known.message}`),
        );
        return false;
      }
    }
    // Look before deleting anything from the device.
    server = (await call(url)).contribution;
    done = there(server.media);
    if (
      (item.edit_id && server.operation_id !== item.edit_id) ||
      item.files.some((f) => !done.has(f.id))
    )
      throw new Stop("waiting", "The server has not confirmed everything yet.");
    await vault.remove(id);
    return true;
  } catch (e) {
    if (e instanceof Stop || !e.status) throw e;
    await note(
      e.status === 404
        ? problem(
            "gone",
            "This draft is no longer on the server, or no longer yours.",
          )
        : problem("refused", e.message),
    );
    return false;
  }

  async function conflict(server) {
    await note(
      problem("conflict", "This draft was also changed somewhere else.", {
        server: {
          answers: server.answers,
          restricted_sections: server.restricted_sections,
        },
      }),
    );
    return false;
  }
}
function classify(e) {
  if (e instanceof Stop) return e;
  if (e.status === 401)
    return new Stop("login", "Please log in again to send your interviews.");
  if (!e.status || e.status >= 500 || e.status === 429)
    return new Stop(
      "waiting",
      e.status
        ? e.message
        : "There is no connection to MAERII. Your interviews are safe on this device and can be sent later.",
    );
  return e;
}
// Checks who is logged in and fetches the current rules before anything is sent.
export async function sendAll({ api, upload, vault, ids, progress }) {
  let kit;
  try {
    const { user } = await api("me");
    if (user.user_id !== vault.ownerId())
      throw new Stop(
        "login",
        "Log in with the account this device was prepared for.",
      );
    kit = await api("offline/kit");
  } catch (e) {
    const known = classify(e);
    throw known instanceof Stop ? known : new Stop("refused", known.message);
  }
  await vault.setKit(kit);
  const sent = [];
  for (const id of ids) {
    progress(id);
    const item = await vault.get(id);
    if (item && (await sendInterview(id, { api, upload, vault, kit })))
      sent.push(item);
  }
  if (sent.length)
    // New contributors are known to the server now, so they can be chosen again.
    await api("offline/kit").then(vault.setKit, () => {});
  return sent;
}
