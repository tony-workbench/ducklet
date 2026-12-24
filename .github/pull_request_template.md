<!-- How this works: CONTRIBUTING.md. Pick one class. Class A fills sections 1 to 4, class B sections 1, 3 and 4.
"None" is an answer; an empty line sends it back. -->

- [ ] **Class A**: something new, anything a learner notices, stored data, or a release
- [ ] **Class B**: a fix, a change inside the code, checks, or documents

**In short.** What changed / what was tested / what remains:

## 1. Why and what

- Source (issue, plan, or section of the docs; a must for class A):
- What changes for the learner:
- Where it differs from the source, and why:

## 2. Stage (class A only)

- [ ] Building and trying it myself are finished on this branch
- After the merge, what is looked at, where (the public demo, a local run), and by whom:

## 3. Tests and evidence

Newest commit this was tested on:

- [ ] `./verify.sh`: <!-- its last line -->
- [ ] `python tests/ui/check_ui.py` and `tests/ui/check_demo.py`, for a changed screen: <!-- their last lines -->
- [ ] Nothing below was made with a stand-in for a model, a service or a screen, or the table says where it was

| # | Scenario and what I did | System, browser, AI service | What happened | Follow-up? |
|---|---|---|---|---|
| 1 | | | | |

**A fix:** the fault before, and the same steps after. Cause, and the test that failed before:

**A changed screen:** pictures or a recording here in the pull request, at 390 and 1280 px, before and after:

| State | Before | After |
|---|---|---|
| As usual | | |
| Pressed, opened or sent | | |
| Failed, empty or not allowed (at least one) | | |

- [ ] Checked against [docs/design/qa.md](../docs/design/qa.md). Pictures of the baseline that change on purpose:

**Known issues and unfinished parts that do not block:**

**Follow-up after the merge** (every row marked above, or none):

## 4. Data, settings, way back

- Stored files or formats that change, and what happens to old ones:
- If it keeps something new: is it removed by `ducklet delete-all` and listed in docs/use.md, Your data?
- New settings, keys or packages, and what has to be set before it works:
- How to undo it, and what undoing it affects:
