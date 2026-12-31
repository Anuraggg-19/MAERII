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

## How answers work

1. `evidence.py` selects accounts that are verified, public, and whose contributor allowed AI use after being told about the outside service. It checks this for every question.
2. `outside.py` searches Serper by material and topic only, and asks Gemini to write. It needs `SERPER_API_KEY` and `GEMINI_API_KEY`; there is no fallback to another company.
3. `ask.py` drops any statement whose quote is not found word for word in its source, that adds numbers, mixes the two kinds of source, or turns one person's experience into a general practice. If nothing usable remains, the sources' own words are shown.

`TEKAIM_DAILY_QUESTIONS` (default 50) limits paid calls per day. The count is kept in memory and restarts with the server.

All permitted passages for the material are sent, so no embedding index is needed yet. Add one when a material has more than 60 passages (`MAX_PASSAGES`).
