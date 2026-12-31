// End-to-end check of the built website. Run `npm run build` first, then `node tests/tekaim.browser.cjs`.
// PYTHON selects the interpreter; CHROMIUM_PATH selects an installed browser.
const { spawn } = require("node:child_process");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");
const { AxeBuilder } = require("@axe-core/playwright");

const root = path.resolve(__dirname, "../..");
const shots = path.resolve(__dirname, "../test-results");
const port = 8765;
const url = `http://127.0.0.1:${port}/`;
const password = "browser-test-pass";

async function main() {
  fs.mkdirSync(shots, { recursive: true });
  const server = spawn(
    process.env.PYTHON || "python",
    ["-B", "tests/tekaim/browser_server.py", String(port)],
    { cwd: root, stdio: "inherit" },
  );
  let browser;
  try {
    for (let i = 0; ; i++) {
      if (
        await fetch(url + "api/tekaim/status").then(
          (r) => r.ok,
          () => false,
        )
      )
        break;
      if (i > 60 || server.exitCode !== null)
        throw new Error("Test server did not start");
      await new Promise((r) => setTimeout(r, 250));
    }
    browser = await chromium.launch({
      executablePath: process.env.CHROMIUM_PATH || undefined,
    });
    const problems = [];
    async function open(viewport = { width: 1280, height: 900 }) {
      const context = await browser.newContext({ viewport });
      const page = await context.newPage();
      page.setDefaultTimeout(8000);
      page.on("pageerror", (e) => problems.push(e.message));
      await page.goto(url + "#experts");
      return page;
    }
    async function login(page, username, secret = password) {
      await page.getByLabel("Username").fill(username);
      await page.getByLabel("Password").fill(secret);
      await page.getByRole("button", { name: "Log in" }).click();
    }
    async function check(page, name) {
      // Judge resting colours, not a hover or a fade in progress.
      await page.mouse.move(0, 0);
      await page.evaluate(() =>
        Promise.all(
          document.getAnimations().map((a) => a.finished.catch(() => {})),
        ),
      );
      await page.screenshot({
        path: path.join(shots, name + ".png"),
        fullPage: true,
      });
      const wide = await page.evaluate(() => {
        const main = document.querySelector(".main-content");
        return main.scrollWidth - main.clientWidth;
      });
      assert.ok(wide <= 1, `${name}: page scrolls sideways by ${wide}px`);
      const axe = await new AxeBuilder({ page })
        .include(".main-content")
        .analyze();
      const serious = axe.violations
        .filter((v) => ["serious", "critical"].includes(v.impact))
        .map(
          (v) =>
            `${v.id}: ${v.nodes.map((n) => n.target + " " + (n.any[0]?.message || "")).join("; ")}`,
        );
      assert.deepEqual(serious, [], name + " accessibility");
    }

    // Admin: a wrong password is refused, then accounts are created.
    const admin = await open();
    await login(admin, "admin", "wrong-password");
    await admin.getByText("Incorrect username or password").waitFor();
    await check(admin, "login");
    await login(admin, "admin");
    await admin.getByRole("button", { name: "Accounts" }).click();
    for (const [username, role] of [
      ["coord", "coordinator"],
      ["rev", "reviewer"],
      ["exp", "expert"],
    ]) {
      await admin.getByLabel("Username").fill(username);
      await admin.getByLabel("Display name").fill("Test " + username);
      await admin.getByLabel("Role").selectOption(role);
      await admin.getByLabel("Starting password").fill(password);
      await admin.getByRole("button", { name: "Create account" }).click();
      await admin.getByText(`Account “${username}” created.`).waitFor();
    }
    await check(admin, "accounts");

    // Coordinator: the form opens only after consent, and problems are explained.
    const coord = await open();
    await login(coord, "coord");
    await coord.getByRole("button", { name: "Register an expert" }).click();
    assert.equal(await coord.getByLabel("District").count(), 0);
    await coord.getByText("The contributor understands and agrees").click();
    await coord.getByRole("button", { name: "Save profile" }).click();
    await coord.getByText("Choose who may see this knowledge.").waitFor();
    await coord.getByLabel("Anyone who uses MAERII").check();
    await coord.getByLabel("Keep me anonymous").check();
    await coord.getByLabel("The contributor agreed verbally").check();
    await coord
      .getByLabel("Language used to explain consent")
      .selectOption("Odia");
    await coord.getByLabel("Name (optional)").fill("Private Name");
    await coord.getByLabel("Collector or gatherer").check();
    await coord.getByLabel("Preferred language").selectOption("Odia");
    await coord.getByLabel("State", { exact: true }).selectOption("Odisha");
    await coord.getByLabel("District").fill("Sample District");
    await coord.getByLabel("Filter materials").fill("flowers");
    assert.equal(await coord.getByLabel("Mahua seed").count(), 0);
    await coord.getByLabel("Mahua Flowers (dried)").check();
    await check(coord, "register");
    await coord.getByRole("button", { name: "Save profile" }).click();
    await coord.getByRole("heading", { name: "Private Name" }).waitFor();
    await check(coord, "profile");
    await coord.getByRole("button", { name: "Edit profile" }).click();
    await coord.getByLabel("Years of experience (optional)").fill("12");
    await coord.getByRole("button", { name: "Save changes" }).click();
    await coord.getByText("12", { exact: true }).waitFor();

    // Questionnaire: questions match the work, and drafts survive.
    await coord.getByRole("button", { name: "Add knowledge" }).click();
    await coord.getByRole("button", { name: "Start questionnaire" }).click();
    await coord.getByText("All answers saved").waitFor();
    assert.equal(
      await coord.getByRole("button", { name: /Products made/ }).count(),
      0,
    );
    await coord
      .getByLabel("What do people call it locally?")
      .fill("Sample name");
    await coord.getByLabel("April").check();
    await coord.getByRole("button", { name: "Next section" }).click();
    await coord.getByRole("button", { name: "Add a method" }).click();
    await coord
      .getByLabel("Describe the method, step by step")
      .fill("Sample method");
    await coord.getByLabel("Keep this section private").check();
    await coord.getByText("All answers saved").waitFor();
    await check(coord, "questionnaire");
    await coord.setViewportSize({ width: 375, height: 740 });
    await check(coord, "questionnaire-phone");
    await coord.setViewportSize({ width: 1280, height: 900 });

    // Files: refused when unsuitable, shown after upload, and removable.
    await coord.getByRole("button", { name: /Photos and files/ }).click();
    const fileInput = coord.getByLabel("File", { exact: true });
    await fileInput.setInputFiles({
      name: "a.zip",
      mimeType: "application/zip",
      buffer: Buffer.from("PK"),
    });
    await coord.getByText("Use a photo, a video").waitFor();
    await fileInput.setInputFiles({
      name: "fake.jpg",
      mimeType: "image/jpeg",
      buffer: Buffer.from("not a photo"),
    });
    await coord.getByLabel("Collecting", { exact: true }).check();
    await coord.getByRole("button", { name: "Upload file" }).click();
    await coord.getByText("Confirm that everyone").waitFor();
    await coord.getByLabel(/Everyone who can be seen/).check();
    await coord.getByRole("button", { name: "Upload file" }).click();
    await coord.getByText(/Use a JPG, PNG or WebP/).waitFor();
    const picture = await coord.screenshot();
    await fileInput.setInputFiles({
      name: "photo.png",
      mimeType: "image/png",
      buffer: picture,
    });
    await coord.getByLabel("Short description (optional)").fill("महुआ sample");
    await coord.getByRole("button", { name: "Upload file" }).click();
    await coord.getByText("File added.").waitFor();
    await coord.waitForFunction(
      () => document.querySelector(".tk-media img")?.naturalWidth > 0,
    );
    await coord.getByLabel("Keep this file private").click();
    // The tick appears only once the server has confirmed it.
    await coord
      .getByRole("checkbox", { name: "Keep this file private", checked: true })
      .waitFor();
    await check(coord, "files");
    await coord.setViewportSize({ width: 375, height: 740 });
    await check(coord, "files-phone");
    await coord.setViewportSize({ width: 1280, height: 900 });
    await fileInput.setInputFiles({
      name: "note.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("%PDF-1.4 sample"),
    });
    await coord.getByLabel("Something else").check();
    await coord.getByLabel(/Everyone who can be seen/).check();
    await coord.getByRole("button", { name: "Upload file" }).click();
    await coord.getByRole("link", { name: "Download PDF" }).waitFor();
    await coord.getByRole("button", { name: "Delete file" }).last().click();
    await coord.getByRole("button", { name: "Yes, delete file" }).click();
    await coord.getByText("File deleted.").waitFor();
    assert.equal(
      await coord.getByRole("link", { name: "Download PDF" }).count(),
      0,
    );

    // A failed save is reported and can be retried without losing answers.
    await coord.route("**/api/tekaim/contributions/*", (route) =>
      route.abort(),
    );
    await coord.getByRole("button", { name: /Costs and selling/ }).click();
    await coord.getByRole("button", { name: "Add a cost" }).click();
    await coord.getByLabel("Amount in rupees").fill("0");
    await coord.getByText("Your latest answers are not saved.").waitFor();
    await coord.getByRole("button", { name: "Log out" }).click();
    await coord.getByText("you are still logged in").waitFor();
    await coord.unroute("**/api/tekaim/contributions/*");
    await coord.getByRole("button", { name: "Try saving again" }).click();
    await coord.getByText("All answers saved").waitFor();

    // Changing pages straight after typing still saves; then the draft resumes.
    await coord
      .getByLabel("Who buys it, or might buy it?")
      .fill("Sample buyer");
    await coord.getByRole("button", { name: /Rangeeni Lac/ }).click();
    await coord.getByRole("heading", { name: "Rangeeni Lac" }).waitFor();
    async function resume(page) {
      await page.goto(url + "#experts");
      await page.reload();
      await page.getByRole("button", { name: /Private Name/ }).click();
      await page.getByRole("button", { name: "Continue" }).click();
    }
    await resume(coord);
    assert.equal(
      await coord.getByLabel("What do people call it locally?").inputValue(),
      "Sample name",
    );
    assert.ok(await coord.getByLabel("April").isChecked());
    await coord.getByRole("button", { name: /Collecting/ }).click();
    assert.equal(
      await coord.getByLabel("Describe the method, step by step").inputValue(),
      "Sample method",
    );
    assert.ok(await coord.getByLabel("Keep this section private").isChecked());
    await coord.getByRole("button", { name: /Costs and selling/ }).click();
    assert.equal(await coord.getByLabel("Amount in rupees").inputValue(), "0");
    assert.equal(
      await coord.getByLabel("Who buys it, or might buy it?").inputValue(),
      "Sample buyer",
    );

    await coord.getByRole("button", { name: /Photos and files/ }).click();
    await coord.getByRole("img", { name: "महुआ sample" }).waitFor();
    assert.ok(await coord.getByLabel("Keep this file private").isChecked());
    await coord.getByRole("button", { name: /Costs and selling/ }).click();

    // A second window cannot silently overwrite newer answers.
    const second = await coord.context().newPage();
    second.setDefaultTimeout(8000);
    await resume(second);
    await second.getByLabel("Scientific name, if known").fill("Newer");
    await second.getByText("All answers saved").waitFor();
    await coord.getByLabel("Who buys it, or might buy it?").fill("Older");
    await coord.getByRole("button", { name: "Open the newer version" }).click();
    await coord.getByText("All answers saved").waitFor();
    assert.equal(
      await coord.getByLabel("Scientific name, if known").inputValue(),
      "Newer",
    );
    await second.close();
    await coord.getByRole("button", { name: "Save and close" }).click();
    await coord.getByRole("button", { name: "Delete draft" }).waitFor();
    await check(coord, "drafts");

    // Reviewer: sees the record but never the private name.
    const reviewer = await open();
    await login(reviewer, "rev");
    await reviewer.getByRole("button", { name: /Unnamed contributor/ }).click();
    await reviewer.getByText("Sample District").waitFor();
    assert.ok(!(await reviewer.content()).includes("Private Name"));
    assert.equal(
      await reviewer.getByRole("button", { name: "Edit profile" }).count(),
      0,
    );

    // Withdrawal takes effect for the reviewer.
    await coord.getByRole("button", { name: "Withdraw consent" }).click();
    await coord.getByRole("button", { name: "Yes, withdraw" }).click();
    await coord.getByRole("button", { name: "Give consent again" }).waitFor();
    assert.equal(
      await coord.getByRole("button", { name: "Continue" }).count(),
      0,
    );
    await coord.getByRole("button", { name: "Delete draft" }).click();
    await coord.getByRole("button", { name: "Yes, delete" }).click();
    await coord.getByText("Nothing recorded yet.").waitFor();
    await reviewer.reload();
    await reviewer.getByRole("button", { name: /Consent withdrawn/ }).click();
    await reviewer.getByText("their details are not shown").waitFor();

    // Expert on a phone: goes straight to their own form.
    const phone = await open({ width: 375, height: 740 });
    await login(phone, "exp");
    await phone.getByRole("heading", { name: "Create your profile" }).waitFor();
    await phone.getByText("I understand and agree").click();
    await check(phone, "phone");
    await phone.getByRole("button", { name: "Log out" }).click();
    await phone.getByRole("button", { name: "Log in" }).waitFor();

    // The main website still works from here.
    await coord.getByRole("button", { name: /Rangeeni Lac/ }).click();
    await coord.getByRole("heading", { name: "Rangeeni Lac" }).waitFor();
    await coord.emulateMedia({ reducedMotion: "reduce" });
    await coord.goto(url + "#experts");
    await coord.evaluate(() => localStorage.setItem("maerii-theme", "light"));
    await coord.reload();
    await coord.getByRole("heading", { name: "Experts" }).waitFor();
    await check(coord, "light");

    // While the module is off, the website shows no trace of it.
    const off = await browser.newPage();
    await off.route("**/api/tekaim/status", (route) =>
      route.fulfill({ json: { enabled: false } }),
    );
    await off.goto(url + "#experts");
    await off.getByText("Select a Material").first().waitFor();
    assert.equal(await off.getByText("Expert Knowledge").count(), 0);

    assert.deepEqual(problems, []);
    console.log("browser checks: ok");
  } finally {
    await browser?.close();
    server.kill();
  }
}
main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
