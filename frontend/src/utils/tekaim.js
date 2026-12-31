// Form rules for expert profiles. The server repeats every check.
export const emptyProfile = {
  name: "",
  state: "",
  district: "",
  block: "",
  village: "",
  contributor_types: [],
  mfp_ids: [],
  years_experience: "",
  language: "",
  contact: "",
};
// Nothing is preselected: consent must be an active choice.
export const emptyConsent = {
  collect: false,
  audience: "",
  attribution: "",
  use_in_answers: false,
  method: "",
  explained_in: "",
};
export function toggle(list, value) {
  return list.includes(value)
    ? list.filter((x) => x !== value)
    : [...list, value];
}
export function profileToForm(profile) {
  return Object.fromEntries(
    Object.keys(emptyProfile).map((key) => [
      key,
      profile[key] ?? emptyProfile[key],
    ]),
  );
}
export function profilePayload(form) {
  const text = (value) => value.trim() || null;
  return {
    ...form,
    name: text(form.name),
    district: form.district.trim(),
    block: text(form.block),
    village: text(form.village),
    contact: text(form.contact),
    // Left blank means "not answered", which is different from zero.
    years_experience:
      form.years_experience === "" ? null : Number(form.years_experience),
  };
}
export function consentPayload(form, role, version) {
  return {
    ...form,
    method: role === "expert" ? "self" : form.method,
    statement_version: version,
  };
}
export function consentProblem(form, role) {
  if (!form.collect) return "Consent is needed before anything is saved.";
  if (!form.audience) return "Choose who may see this knowledge.";
  if (!form.attribution) return "Choose how to be credited.";
  if (!form.explained_in) return "Choose the language used to explain consent.";
  if (role !== "expert" && !form.method) return "Choose how consent was given.";
  return "";
}
export function profileProblem(form, attribution) {
  if (attribution === "named" && !form.name.trim())
    return "Enter a name, or choose a different way to be credited.";
  if (!form.state) return "Choose a state.";
  if (!form.district.trim()) return "Enter a district.";
  if (!form.contributor_types.length)
    return "Choose at least one kind of work.";
  if (!form.mfp_ids.length) return "Choose at least one material.";
  if (!form.language) return "Choose a preferred language.";
  const years = form.years_experience;
  if (
    years !== "" &&
    !(Number.isInteger(+years) && +years >= 0 && +years <= 90)
  )
    return "Years of experience must be a whole number from 0 to 90.";
  return "";
}
// Zero is an answer; blank text, empty lists and blank rows are not.
export function isAnswered(value) {
  if (Array.isArray(value)) return value.some(isAnswered);
  if (value && typeof value === "object")
    return Object.values(value).some(isAnswered);
  if (typeof value === "string") return value.trim() !== "";
  return value !== null && value !== undefined;
}
export function sectionProgress(section, answers) {
  const done = section.questions.filter((q) => isAnswered(answers[q.id]));
  return { answered: done.length, total: section.questions.length };
}
export function formatSize(bytes) {
  const mb = bytes / (1024 * 1024);
  if (mb >= 1) return `${Math.round(mb * 10) / 10} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}
export function fileKind(file) {
  const start = file.type.split("/")[0];
  return (
    { image: "photo", video: "video", audio: "audio" }[start] ||
    (file.type === "application/pdf" ? "document" : "")
  );
}
// A quick check before a slow upload; the server decides from the content.
export function fileProblem(file, media, limits) {
  if (!file.size) return "This file is empty.";
  const kind = fileKind(file);
  if (!kind) return "Use a photo, a video, an audio recording or a PDF.";
  const { max_bytes, max_count, group, label } = limits[kind];
  if (file.size > max_bytes)
    return `This file is ${formatSize(file.size)}. The limit is ${formatSize(max_bytes)}.`;
  if (media.filter((m) => group.includes(m.kind)).length >= max_count)
    return `The limit is ${max_count} ${label}. Delete one first.`;
  return "";
}

export const monthName = (month) =>
  new Date(month + "-01T00:00:00Z").toLocaleDateString("en-IN", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });

const nameWords = (text) =>
  (text || "")
    .toLowerCase()
    .split(/[^\p{L}\p{M}\p{N}]+/u)
    .filter(Boolean)
    .map((w) => (w.length > 3 ? w.replace(/s$/, "") : w));
// Local accounts of the same product. The material's own name does not count, so
// "Mahua pickle" fits "Mahua Flower Pickle" but not "Mahua Flower Laddu".
// One exact statement: the account, its version, and the answer within it.
export const statementTarget = (source, label) => ({
  kind: "expert",
  contribution_id: source.contribution_id,
  version: source.version,
  passage_id: source.passage_id,
  label,
});
export const statementKey = (s) =>
  `${s.contribution_id}/${s.version}/${s.passage_id}`;

export function localFor(product, items, material) {
  const own = new Set(nameWords(material));
  const words = new Set(nameWords(product));
  return items.filter((item) => {
    const said = nameWords(item.product).filter((w) => !own.has(w));
    return said.length > 0 && said.every((w) => words.has(w));
  });
}
