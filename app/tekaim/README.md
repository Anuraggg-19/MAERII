# Expert Knowledge Module (TEKAIM, in development)

Collects knowledge from tribal experts, with consent and human review. It is off by default. Accounts, expert profiles, consent, the questionnaire with saved drafts, file uploads, submission and review are available under **Expert Knowledge** in the sidebar. Every material page also has an **Ask** box. The consent wording in `app/tekaim/options.py` is a draft and must be approved before real contributors use it.

Add to the root `.env`, then restart the server:

```dotenv
TEKAIM_ENABLED=true
TEKAIM_SECURE_COOKIE=false   # must be true when served over HTTPS
```

Install the new image package once with `python -m pip install -r requirements.txt`.

Uploaded files are stored in `data/tekaim_media`, not in Neo4j. Set `TEKAIM_MEDIA_DIR` to use another folder. **Back this folder up together with the database**: an Aura snapshot does not include it.

Create the first administrator (prompts for a password; Neo4j must be reachable):

```bash
python scripts/create_tekaim_admin.py your-username
```

Roles are `expert`, `coordinator`, `reviewer` and `admin`. Records use only `Tekaim*` labels in Neo4j, so existing materials and saved results are not modified.

Run its tests without a database:

```bash
python -m pip install -r requirements-dev.txt
python -m pytest tests/tekaim -q
```

The website tests use sample data in memory, so they also need no database. For the browser test, set `PYTHON` if `python` is not the environment with the packages above, and `CHROMIUM_PATH` if Playwright's own browser is not installed.

```bash
cd frontend
npm test
npm run build
node tests/tekaim.browser.cjs
```

To also run the storage tests against real Neo4j, start a disposable local one and set `TEKAIM_TEST_NEO4J_URI`. These tests delete data, so they refuse any address that is not on this computer.

```bash
docker run -d --rm --name maerii-test-neo4j -p 127.0.0.1:7688:7687 -e NEO4J_AUTH=neo4j/test-only-pass neo4j:5-community
TEKAIM_TEST_NEO4J_URI=bolt://127.0.0.1:7688 python -m pytest tests/tekaim -q
```

Questions live in `questions.py`. Change `QUESTIONNAIRE_VERSION` whenever their meaning changes.

## Demonstration

See [docs/TEKAIM_DEMO.md](../../docs/TEKAIM_DEMO.md). `demo.py` holds clearly marked, made-up samples; `scripts/tekaim_demo.py` adds, rehearses and removes them. `node tests/tekaim.demo.browser.cjs` follows the same steps in a browser.

## Check the Live Database

Run this on the computer that has your `.env` and `data/` folder. It only reads, and prints counts without credentials.

```bash
python scripts/check_live.py
```

## Corrections and feedback

- **Versions.** Submitted knowledge is never edited. `reviews.correct` opens a linked draft (`parent_id`, `entry_id`, `version`) with its own copies of the files. The approved version stays in use until a reviewer verifies the new one; `store.promote` then makes one current and the other `superseded` in a single transaction. The reviewer sees every difference (`versions.py`). Records from before this feature are version 1 and need no migration.
- **Kept evidence.** Every submission stores exactly what was submitted and the consent it was made under, even if it is returned and rewritten.
- **On hold.** A reviewer can stop the use of a verified account at once and release it later. Only the contributor's side can change what it says.
- **Feedback** (`feedback.py`). Logged-in experts, coordinators and reviewers can report a statement or a gap in an answer. A report publishes and changes nothing, except that a privacy report immediately puts the account on hold, or blocks the web page for that material, until a reviewer has checked it. Releasing the account is a separate step from closing the report.
- A reviewer can stop one statement being used for one topic, ask the contributor for a correction, hold the account, or record that new knowledge is needed. The reporter sees the outcome.
- A report is about one exact statement: the account, its version and a `passage_id` such as `prices:0` (the question and the row in the stored answer). Excluding one price leaves the others in use, on every page. Older reports gave only the question's name. If that fits several statements, all of them stay out of use until a reviewer chooses which one was meant.

## Comparing accounts

`compare.py` points out possible repeats, disagreements, differences explained by the circumstances, and missing context. It compares only the same material and plant part, question by question, and always shows both original answers. It uses rules, not AI, and sends nothing anywhere. Units are converted only when that is certain: not months to days, and not a basket to kilograms.

The reviewer records how two accounts relate: separate, the same knowledge, or not settled. Every decision is kept with its reason. It applies only to the exact text that was compared, so a new version needs a new decision. Accounts are never merged or deleted; linked ones count as one account in an answer. Someone who recorded either account cannot decide.

Known limits: conditions such as sun, shade, mat or tin are recognised from a word list in English and basic Hindi. "Nothing noticed" does not mean that two accounts agree.

## How answers work

1. `scope.py` works out the material, plant part, topic and state from the question, using the catalogue and no AI. Unrelated or unclear questions, and questions about another part or material, stop here: nothing is searched, sent or counted.
2. `evidence.py` selects accounts that are verified, public, and whose contributor allowed AI use after being told about the outside service. `privacy.py` withholds any answer that may contain a name, contact detail or exact place, and the reviewer is told. This is checked for every question, again before anything is sent, and again before the answer is returned.
3. `outside.py` searches Serper by material and topic only. The excerpt itself must be about the same material, plant part and topic. Its title can only say which material "they" are.
4. Gemini **chooses** which evidence is relevant. It does not write the answer. `ask.py` shows the chosen evidence complete and in the source's own words, so an answer cannot drop a "do not", change a number or generalise. If Gemini is unavailable, evidence is picked by topic. If Gemini replies but leaves a published excerpt out, it stays out.
5. Each asked topic shows local evidence, published evidence, or says which is missing and why. A stored answer expires with the oldest published excerpt it uses, after 24 hours at most.

Needs `SERPER_API_KEY` and `GEMINI_API_KEY`; there is no fallback to another company. `TEKAIM_DAILY_QUESTIONS` (default 50) limits paid questions per day. The count is kept in memory and restarts with the server.

Known limits:

- Answers are in the source's language, not translated.
- Question words are recognised in English and basic Hindi and Marathi. When unsure, MAERII asks the visitor to rephrase.
- Names of people other than the contributor are found only with a title such as "Shri", so reviewers must still check.
- At most 60 passages per material are considered (`MAX_PASSAGES`), found by topic rather than by meaning.

## Local knowledge in Overview, What to Make and Market Prices

`app/tekaim/engines.py` adds verified accounts to these pages. It uses the same permission rules as **Ask** and reads them every time a page is opened.

- MAERII's own results, new or saved, are never changed, and nothing is generated again. A withdrawn, corrected or paused account disappears from every page at once.
- No AI or search service is used, so this costs nothing.
- A rate such as "₹200 per kg" is worked out only when the whole stated quantity is understood, such as `1/2 kg` or `2 x 500 g`. Otherwise MAERII asks for the weight or pack size and leaves the price out of comparisons.
- Local prices, costs, the government support price and online prices stay separate. Two local prices are compared only when the product, unit, state, market, season and recording year are all stated and the same. The demand score does not change.
- Business Plan and the assistant do not use local knowledge.

## Offline interviews (switched off)

Coordinators and experts can record interviews without internet and send them later. **Keep this off until the mentors approve the rules below.** To try it, add this to `.env` and restart the server:

```dotenv
TEKAIM_OFFLINE_ENABLED=true
```

It needs a secure address: `https://…`, or `http://localhost` on the same computer. Another phone or laptop on a plain `http://` address cannot use it.

- **Prepare** the device once while online, under **Offline interviews**. The person confirms that the device is their own and chooses a passcode.
- **Stored on the device:** unfinished interviews, their files, the names of the person's own contributors, and the forms. Never other people's entries, review lists, passwords or logins. Everything except the time of preparation, the account's internal ID and the number and sizes of records is encrypted.
- **Sending** starts by itself when the page is open, unlocked, online and logged in. Consent goes first, then the draft, answers and files. Repeating a request never creates a second record. The copy on the device is deleted only after the server confirms everything.
- **It stops and asks** if consent was withdrawn, if the consent text or questions changed, or if the draft was also changed elsewhere. Nothing is submitted for review by itself.
- After 7 days a warning is shown. Nothing is deleted without being asked.
- Switching the setting off stops new interviews. Prepared devices can still send what they hold.

Limits: a forgotten passcode cannot be recovered. MAERII cannot erase a lost device remotely, and a weak passcode could be guessed by someone who has it. The browser may delete stored interviews if its data is cleared, and some browsers do so after a long time without use. Encryption does not protect against malware on an unlocked device. A withdrawal is noticed only when the device is next online.

Files: `frontend/public/sw.js` (opens the website offline), `frontend/src/services/vault.js` (encrypted storage), `frontend/src/utils/offline.js` (sending). Tests: `tests/tekaim/test_offline.py`, `frontend/tests/offline.test.js` and, after a build, `node tests/tekaim.offline.browser.cjs`.
