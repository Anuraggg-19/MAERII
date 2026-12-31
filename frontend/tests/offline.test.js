import assert from "node:assert/strict";
import test from "node:test";
import {
  Stop,
  asSeparateDraft,
  buildSections,
  differences,
  edited,
  isOld,
  needsSending,
  newInterview,
  orphans,
  sendAll,
  sendInterview,
} from "../src/utils/offline.js";

const QUESTIONNAIRE = {
  version: "1",
  parts: ["Leaves", "Flowers"],
  material_parts: { 25: ["Flowers"] },
  sections: [
    {
      id: "material",
      title: "Material",
      questions: [
        { id: "plant_part", label: "Part", kind: "one" },
        { id: "dry", label: "Dry?", kind: "text", mfp_ids: [25] },
      ],
    },
    {
      id: "collecting",
      title: "Collecting",
      roles: ["collector"],
      questions: [{ id: "how", label: "How?", kind: "text" }],
    },
  ],
};
const KIT = {
  user: { user_id: "me" },
  options: { consent: { version: "c1" } },
  questionnaire: QUESTIONNAIRE,
  materials: [{ mfp_id: 25, name: "Mahua Flowers" }],
};
const FILE = { id: "f1", name: "a.jpg", type: "image/jpeg" };
const failure = (status, message = "no") =>
  Object.assign(new Error(message), status ? { status } : {});

// A device and a server small enough to read. `fail(step, count)` returns "before" or
// "after" to lose a request, or the reply to a request that did arrive.
function world(changes = {}, fail = () => null) {
  const item = {
    ...newInterview({
      kit: KIT,
      mfpId: 25,
      roles: ["collector"],
      person: {
        profile_id: "p1",
        person: "Sample",
        profile: { name: "Sample" },
        consent: { statement_version: "c1" },
      },
    }),
    answers: { how: "By hand" },
    files: [FILE],
    ...changes,
  };
  const device = new Map([[item.id, item]]);
  const server = { profiles: {}, drafts: {}, status: "given", uploads: 0 };
  const count = {};
  const step = (name, run) => {
    count[name] = (count[name] || 0) + 1;
    const lost = fail(name, count[name], server);
    if (lost === "before") throw failure();
    const result = structuredClone(run());
    if (lost === "after") throw failure();
    return result;
  };
  const vault = {
    ownerId: () => "me",
    setKit: async () => {},
    get: async (id) => structuredClone(device.get(id)) || null,
    update: async (id, change) => {
      const next = { ...device.get(id), ...change(device.get(id)) };
      device.set(id, next);
      return structuredClone(next);
    },
    remove: async (id) => device.delete(id),
    getFile: async () => "bytes",
  };
  const api = async (path, { method, body } = {}) => {
    const id = path.split("/")[1];
    if (path === "me") return step("me", () => ({ user: { user_id: "me" } }));
    if (path === "offline/kit") return KIT;
    if (path === "profiles")
      return step("profile", () => {
        server.profiles[body.profile_id] ??= body;
        return { profile: { consent: { status: server.status } } };
      });
    if (path === "contributions")
      return step("create", () => {
        server.drafts[body.contribution_id] ??= {
          status: "draft",
          revision: 1,
          answers: {},
          restricted_sections: [],
          media: [],
        };
        return { contribution: server.drafts[body.contribution_id] };
      });
    const draft = server.drafts[id];
    if (!draft) throw failure(404);
    if (method !== "PUT") return step("read", () => ({ contribution: draft }));
    return step("save", () => {
      if (draft.operation_id !== body.operation_id) {
        if (draft.revision !== body.revision) throw failure(409);
        Object.assign(draft, body, { revision: draft.revision + 1 });
      }
      return { contribution: draft };
    });
  };
  const upload = async (id, blob, file) =>
    step("upload", () => {
      const { media } = server.drafts[id];
      if (!media.some((m) => m.upload_id === file.id)) {
        server.uploads++;
        media.push({ upload_id: file.id });
      }
    });
  const send = () => sendInterview(item.id, { api, upload, vault, kit: KIT });
  return { item, device, server, send, api, upload, vault };
}

test("offline questions match the rules the server uses", () => {
  const [first, second] = buildSections(QUESTIONNAIRE, ["collector"], 25);
  assert.deepEqual(first.questions[0].options, ["Flowers"]);
  assert.equal(first.questions.length, 2);
  assert.equal(second.id, "collecting");
  const other = buildSections(QUESTIONNAIRE, ["artisan"], 6);
  assert.deepEqual(
    other.map((s) => s.questions.map((q) => q.id)),
    [["plant_part"]],
  );
  assert.deepEqual(other[0].questions[0].options, QUESTIONNAIRE.parts);
});

test("an interview arrives and then leaves the device", async () => {
  const w = world();
  assert.equal(await w.send(), true);
  assert.equal(w.device.size, 0);
  assert.equal(w.server.drafts[w.item.id].answers.how, "By hand");
  assert.equal(w.server.drafts[w.item.id].status, "draft");
});

for (const name of ["profile", "create", "read", "save", "upload"])
  for (const lost of ["before", "after"])
    test(`connection lost ${lost} "${name}" arrives; a second try sends one of each`, async () => {
      const w = world({}, (step, n) =>
        step === name && n === 1 ? lost : null,
      );
      await assert.rejects(w.send(), (e) => e instanceof Stop);
      assert.equal(w.device.size, 1);
      assert.equal(await w.send(), true);
      assert.equal(w.device.size, 0);
      assert.equal(Object.keys(w.server.profiles).length, 1);
      assert.equal(Object.keys(w.server.drafts).length, 1);
      assert.equal(w.server.uploads, 1);
      assert.equal(w.server.drafts[w.item.id].revision, 2);
    });

test("answers edited after a lost reply are not a conflict", async () => {
  const w = world({}, (step, n) =>
    step === "save" && n === 1 ? "after" : null,
  );
  await assert.rejects(w.send());
  await w.vault.update(w.item.id, () => edited({ answers: { how: "Newer" } }));
  assert.equal(await w.send(), true);
  assert.equal(w.server.drafts[w.item.id].answers.how, "Newer");
});

test("a change made elsewhere keeps both versions", async () => {
  const w = world({}, (step, n, server) => {
    if (step === "read" && n === 1)
      Object.assign(Object.values(server.drafts)[0], {
        revision: 5,
        operation_id: "someone",
        answers: { how: "Theirs" },
      });
    return null;
  });
  assert.equal(await w.send(), false);
  const kept = w.device.get(w.item.id);
  assert.equal(kept.problem.kind, "conflict");
  assert.equal(kept.answers.how, "By hand");
  assert.equal(w.server.drafts[w.item.id].answers.how, "Theirs");
  assert.deepEqual(differences(kept.sections, kept, kept.problem.server), [
    { label: "How?", mine: "By hand", theirs: "Theirs" },
  ]);
  const copy = asSeparateDraft(kept);
  assert.ok(copy.id !== kept.id && copy.files[0].id !== FILE.id);
  assert.ok(!copy.created && !copy.problem && needsSending(copy));
});

test("withdrawn consent, a new consent text or new questions stop before answers are sent", async () => {
  const withdrawn = world();
  withdrawn.server.status = "withdrawn";
  assert.equal(await withdrawn.send(), false);
  assert.deepEqual(withdrawn.server.drafts, {});
  const old = world({ consent: { statement_version: "c0" } });
  assert.equal(await old.send(), false);
  assert.equal(old.device.get(old.item.id).problem.kind, "consent");
  assert.deepEqual(old.server.profiles, {});
  const questions = world({ questionnaire_version: "0" });
  assert.equal(await questions.send(), false);
  assert.equal(
    questions.device.get(questions.item.id).problem.kind,
    "questions",
  );
});

test("an expired login or another account sends nothing", async () => {
  for (const me of [
    async () => {
      throw failure(401);
    },
    async () => ({ user: { user_id: "someone else" } }),
  ]) {
    const w = world();
    await assert.rejects(
      sendAll({
        ...w,
        api: (path, o) => (path === "me" ? me() : w.api(path, o)),
        ids: [w.item.id],
        progress: () => {},
      }),
      (e) => e.reason === "login",
    );
    assert.deepEqual(w.server.profiles, {});
    assert.equal(w.device.size, 1);
  }
});

test("a refused file stays on the device with the reason", async () => {
  const w = world();
  const refused = async () => {
    throw failure(422, "Photos can be at most 5 MB");
  };
  const done = await sendInterview(w.item.id, {
    ...w,
    upload: refused,
    kit: KIT,
  });
  assert.equal(done, false);
  assert.match(w.device.get(w.item.id).problem.text, /a\.jpg.*5 MB/);
});

test("the seven-day warning and answers without a place", () => {
  const day = 24 * 60 * 60 * 1000;
  const item = world().item;
  const start = new Date(item.created_at).getTime();
  assert.equal(isOld(item, start + 6 * day), false);
  assert.equal(isOld(item, start + 8 * day), true);
  const fewer = { ...QUESTIONNAIRE, sections: [QUESTIONNAIRE.sections[0]] };
  assert.deepEqual(
    orphans(item, fewer).map((q) => q.id),
    ["how"],
  );
});
