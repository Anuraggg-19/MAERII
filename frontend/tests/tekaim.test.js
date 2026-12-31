import test from "node:test";
import assert from "node:assert/strict";
import {
  consentPayload,
  consentProblem,
  emptyConsent,
  emptyProfile,
  isAnswered,
  profilePayload,
  profileProblem,
  profileToForm,
  sectionProgress,
  toggle,
} from "../src/utils/tekaim.js";

const profile = {
  ...emptyProfile,
  name: "Sample",
  state: "Odisha",
  district: "Sample",
  contributor_types: ["collector"],
  mfp_ids: [25],
  language: "Odia",
};
const consent = {
  ...emptyConsent,
  collect: true,
  audience: "public",
  attribution: "named",
  method: "verbal",
  explained_in: "Odia",
};

test("consent starts with nothing chosen", () => {
  assert.equal(emptyConsent.collect, false);
  assert.equal(emptyConsent.audience, "");
  assert.equal(emptyConsent.use_in_answers, false);
});
test("every consent answer is required", () => {
  assert.equal(consentProblem(consent, "coordinator"), "");
  for (const key of [
    "collect",
    "audience",
    "attribution",
    "explained_in",
    "method",
  ])
    assert.ok(consentProblem({ ...consent, [key]: "" }, "coordinator"), key);
  assert.equal(consentProblem({ ...consent, method: "" }, "expert"), "");
});
test("an expert always consents for themselves", () => {
  assert.equal(consentPayload(consent, "expert", "v1").method, "self");
  assert.equal(consentPayload(consent, "coordinator", "v1").method, "verbal");
});
test("profile checks", () => {
  assert.equal(profileProblem(profile, "named"), "");
  assert.ok(profileProblem({ ...profile, name: " " }, "named"));
  assert.equal(profileProblem({ ...profile, name: "" }, "anonymous"), "");
  for (const years of ["-1", "91", "2.5"])
    assert.ok(profileProblem({ ...profile, years_experience: years }, "named"));
});
test("blank answers stay blank, zero stays zero", () => {
  assert.equal(profilePayload(profile).years_experience, null);
  assert.equal(
    profilePayload({ ...profile, years_experience: "0" }).years_experience,
    0,
  );
  assert.equal(profilePayload(profile).village, null);
  assert.equal(
    profileToForm({ ...profile, years_experience: 0 }).years_experience,
    0,
  );
  assert.equal(profileToForm({ ...profile, village: null }).village, "");
});
test("toggle adds and removes", () => {
  assert.deepEqual(toggle([1], 2), [1, 2]);
  assert.deepEqual(toggle([1, 2], 1), [2]);
});
test("zero counts as answered, blanks and empty rows do not", () => {
  for (const value of [0, "x", ["May"], [{}, { amount: 0 }]])
    assert.equal(isAnswered(value), true);
  for (const value of ["", " ", null, undefined, [], [{}], [{ name: " " }]])
    assert.equal(isAnswered(value), false);
});
test("section progress", () => {
  const section = { questions: [{ id: "a" }, { id: "b" }] };
  assert.deepEqual(sectionProgress(section, { a: "x", c: "y" }), {
    answered: 1,
    total: 2,
  });
});
