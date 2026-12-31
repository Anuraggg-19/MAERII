# Mahua Pilot: Demonstration Guide

About 10 minutes. It shows one path: **knowledge is shared with consent, a person checks it, and MAERII uses it with credit.**

The sample accounts are **made up**. They were not collected from anyone. MAERII labels them "Made-up sample" on every screen and in every answer. Do not present them as tribal knowledge.

## Set up once

Run these from the project folder with your Python environment active and Aura running. **Take and download an Aura snapshot first**, because the module adds its own records.

1. Install packages and build the website:

   ```powershell
   python -m pip install -r requirements.txt
   ```

   ```powershell
   npm --prefix frontend ci
   ```

   ```powershell
   npm --prefix frontend run build
   ```

2. Add this line to `.env`. `GEMINI_API_KEY` and `SERPER_API_KEY` must be there too.

   ```dotenv
   TEKAIM_ENABLED=true
   ```

3. Check the database. This only reads:

   ```powershell
   python scripts/check_live.py
   ```

4. Create your administrator account:

   ```powershell
   python scripts/create_tekaim_admin.py your-username
   ```

5. Start the website, open <http://localhost:8000>, and log in under **Expert Knowledge**:

   ```powershell
   python -m uvicorn app.server:app --port 8000
   ```

6. Under **Accounts**, create a coordinator called `coord` and a reviewer called `rev`.

7. In a second terminal, add the samples:

   ```powershell
   python scripts/tekaim_demo.py add --coordinator coord
   ```

## Rehearse

This asks the mentors' question using the real Gemini and Serper accounts, prints the answer, and checks it:

```powershell
python scripts/tekaim_demo.py ask
```

Every line should start with `OK`. If one says `FAIL`:

| Line | What to check |
|---|---|
| Questions about seeds and railways were stopped | **Stop** and report it |
| Serper found suitable published sources | `SERPER_API_KEY`, remaining credits, internet connection. Otherwise no page was clearly about Mahua flowers |
| Gemini chose the evidence | `GEMINI_API_KEY`, `GEMINI_MODELS`, today's quota. Until it works, evidence is picked by topic |
| Both drying methods, storage sample | Were the samples added, and consent not withdrawn? Remove and add them again |
| Samples are labelled, private samples stayed out | **Stop.** Do not demonstrate, and report it |

## Show it

Use three browser windows that do not share a login, for example Chrome, a private Chrome window, and Edge.

| Step | Do | Point out |
|---|---|---|
| 1. A visitor asks | Open **Mahua Flowers (dried)** and click the first example question | Collecting, drying and storing are separate. Two people dry differently, and both are shown. Published sources are labelled and linked. All text is in the source's own words |
| 2. The gap | Look at **Storing and preserving** | No local account covers it yet |
| 3. A person checks | Log in as `rev`, open the waiting account, **Start review**, read it, **Verify** | Nothing is used until a person has verified it |
| 4. The gap closes | Ask the same question again | The storage account now appears |
| 5. The contributor decides | Log in as `coord`, open **Sample person 1**, **Withdraw consent**, then ask again | That account is gone from the new answer |
| 6. Sharing knowledge | As `coord`, choose **Register an expert** | Consent comes first, and the questions fit the person's work |

One more verified sample is marked "Only the MAERII team". It never appears in answers, which shows that **verified does not mean public**.

To show both engines, open **Mahua Flowers (dried)** and do not ask anything:

- **Overview** and **What to Make** show both drying methods, and the storage method once it is verified. In What to Make, if MAERII suggests a laddu, that product's card also shows the local method.
- **Market Prices** shows two local prices, ₹41 per kg and ₹44 per kg (given as ₹4,400 per quintal). MAERII does not compare them, because the market and season differ. Online prices and the demand score stay as they were.
- After **Withdraw consent** in step 5, open these pages again: that account is gone, and MAERII's own results have not changed. **Mahua seed** shows none of it.

To reset between demonstrations, remove the samples and add them again.

To show a comparison: as `rev`, open the verified account from Jharkhand. MAERII points out that it dries for 6 days under a roof while another dries for 4 days in the sun, and that both may be right. Use **Record a decision**.

To show a correction: as `coord`, open a verified sample, choose **Start correction**, change an answer and submit. Ask again: the old answer is still used. Verify it as `rev`, who sees the before and after, and ask once more. To show feedback, use **Report this** in an answer while logged in as `coord`, then open **Feedback** as `rev`.

Also worth showing: on the flowers page, ask **How do I dry Mahua seeds?** MAERII offers the seed page instead of mixing them up. Ask about a railway timetable, and it declines.

## Clean up

This deletes only the marked samples and anything recorded under them:

```powershell
python scripts/tekaim_demo.py remove
```

**Remove the samples before real contributors or the public use the site.** Until then, every visitor's answers can include them.

## What the pilot does not do yet

- Languages other than English in the forms. Offline use is built, but switched off until the mentors approve its rules.
- Expert knowledge inside Business Plan or the assistant.
- Recognising the same knowledge in every wording or language: the reviewer gets hints from a list of common words only.
- Reading full published papers: published statements come from short search excerpts.
- Uploaded files stay on the computer that runs MAERII.

## Decisions needed from the mentors

1. Approve the consent wording in `app/tekaim/options.py`, which names Google Gemini.
2. Approve the questions in `app/tekaim/questions.py`.
3. Should withdrawing delete a person's record completely? Today it is hidden and no longer used, but kept.
4. Contributors who chose "Anyone who uses MAERII" but did not allow AI answers: may their words be shown on the material pages? No AI is involved there, but today they are left out.
5. Approve the rules for offline interviews in `app/tekaim/README.md`.
6. Who will be the reviewers, and who is the first real contributor?
