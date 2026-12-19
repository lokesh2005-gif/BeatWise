# Submission Checklist

Deadline: **20 December, 6:30 pm IST** (recommended internal cutoff: **4:30 pm IST**).

- [ ] **GitHub repo:** Push `master` and tag `v1.0` (`git push origin master --tags`). Make the repo **Public** (or invite the reviewer's GitHub handle if private). Verify in an **incognito/private browser window** that the repo URL loads without login.
- [ ] **README renders:** Check `README.md` on GitHub (links to `reports/`, `docs/`, and `ASSUMPTIONS.md` resolve).
- [ ] **One-command run:** Verified via `scripts/clean_room_test.sh` against `run.sh` from a fresh clone.
- [ ] **All checks green:** `make lint`, `make test`, `make test-js`, and `python scripts/verify_numbers.py` all pass.
- [ ] **AI-USAGE.md:** Fill in the `"In my own words"` section at the bottom of `AI-USAGE.md` and commit before pushing.
- [ ] **Walkthrough video (5–6 min):** Record using `docs/VIDEO_SCRIPT.md`. Host as **Unlisted YouTube** or **Google Drive ("Anyone with the link" -> Viewer)** and verify in an incognito window that it plays without requiring login.
- [ ] **Submission email:** Fill placeholders in `docs/SUBMISSION_EMAIL.md` and send to `fde@agentmail.to`.
