# Pick-up note for the Operations branch

Written 2027-01-02 by a cloud session that carried the desktop lab session's work while the
desktop session waited for its usage to reset. The desktop session owns
`claude/ftx-operations` again from now on. Everything here is `SIMULATED`; nothing ran on the
two real nodes, a radio or a phone.

## Where the branch stands

- **Branch:** `claude/ftx-operations`, draft pull request #443 into `ftx-2027-iec`, opened by
  the cloud session. The desktop's last commit was `27d8f47e`; the cloud session added the
  commits after it, listed below. Nothing was force pushed and nothing was merged.
- **What the cloud session added:**
  - `ab22f084` the documents: CHANGELOG (B-116, and `ftx_web_name.py` in the B-115 entry),
    DEPLOYMENT-GUIDE ("The Operations page and the log", and "What you can do" in section 8),
    EXERCISE-CARDS, VERIFICATION-AND-BACKLOG (B-116 row, B-115 row), VALIDATION-TEST (V-85
    the page, V-86 the log, V-87 the standby's rows, and the B-116 row of the table), the step
    count in FINAL-SPRINT-RESULT, and the module rows in `os/ftx-2027-iec/README.md` and
    `templates/README.md`.
  - `0e4ca63b` the fresh-card rehearsal: `FRESH-CARD-REHEARSAL.md` (steps R-0 to R-11) and
    `test/ftx-2027-iec/fresh-card-rehearsal.sh` with `test/unit/ftx_fresh_card_rehearsal.bats`.
    The driver refuses any target that is not a virtual machine carrying
    `/etc/fml-rehearsal-vm`, refuses node addresses and Raspberry Pis, and refuses an area file
    inside the repository. The real exercise area is read at run time from a private file; it is
    not in the repository and must not be.
  - `c1c27260` the marking test's count of page templates (GitHub's Python job).
  - This note.
- **Nothing in the Operations code changed.** The cloud session did not touch any module, page
  or unit file of the desktop's work; the only test it changed is the marking count above.

## What passed, failed or did not run

| Check | Result |
| --- | --- |
| The branch's own tests (`test_ftx_operations*.py`, `test_ftx_standby.py`, status, join, look, render), cloud machine | 349 passed; `test_a_close_view_enlarges_the_deepest_picture_there_is` needs Pillow, which the cloud machine's old environment lacks; with Pillow 13: all 19 of that file passed |
| `test/unit/test_validate.py` after the new steps and rows | 67 passed |
| `bats test/unit/ftx_fresh_card_rehearsal.bats` | 7 passed; all 7 fail with the script moved aside |
| `tools/lint.sh` on `27d8f47e`, cloud machine | Every linter passed. `mutation-check` and `coverage-check` stopped because the suite has the 3 `test_ftx_setup.py` failures that happen only on the cloud machine (they pass on GitHub), and the Pillow test above |
| `tools/validate-docs.sh`, `markdownlint-cli2 '**/*.md'` after the documents | exit 0, 0 issues |
| GitHub's checks on PR #443 | At `d2cdc445`, **Python failed**: `test_ftx_marking.py` counted 4 page templates and the branch's `do.html` made 5. Fixed in `c1c27260` (the count; `do.html` has the marking's place). At `0962747a`, which adds this note, **all 21 jobs passed**, the arm64 install and the exercise-day soak included. The commit after it changes only this row |
| Review C recheck | Done **against the code only**: all eight fixes are in it (coordinates with distance and direction in the emergency box, last Wi-Fi known, emergencies first in the list, a sign of life, markers kept apart, the strong border on "Not current", "Quiet when last seen", "Quiet may only mean out of range"). The simulated stakeholders were not asked again; that is still open |
| Reviews D and E | Not run: review D needs the virtual mules with faults staged |
| The fresh-card rehearsal | Not run: it needs the desktop's VMs and the Android emulator |
| The page checks with Chromium (`operations_layout.py`) | Not run on the cloud machine (no Chromium). GitHub's `Setup pages on phone screens` job runs them |

## What is left, in order

1. **Review C again with the stakeholders**, then **review D** (faults staged on the two
   virtual mules, reviewers not told the fault) and **review E**, as the desktop's approved plan
   says. Apply any fixes with tests.
2. **Read PR #443's checks.** If one is red, fix its cause on this branch.
3. **The fresh-card rehearsal** (the Program Owner's request of 2027-01-01, 11:18 PM): follow
   `FRESH-CARD-REHEARSAL.md` on two new blank Debian 13 VMs, not the existing virtual mules.
   Supply, outside the repository: the VMs with `/etc/fml-rehearsal-vm` and a blank snapshot,
   a private two-VM network for the cable, the area file, the ATAK APK and two emulators, and
   the rehearsal passwords. Push the branch first: the one-line install fetches from GitHub.
   Report each step as real Debian, emulated Android or simulated.
4. **"Before the exercise"** page: built 2027-01-02 (`ftx_before.py`, B-117).
5. **Full lint once on the final code**, then take PR #443 out of draft when its checks pass.
   Merging it needs the Program Owner's yes (the lab plan allows new draft pull requests only;
   "You can merge that and other open PRs that are done" was about finished PRs into
   `ftx-2027-iec`).

The stop for new code is Saturday 2027-01-02, 10 PM Mountain. After it, fixes only.

## Where to resume

`git fetch github claude/ftx-operations` and check out its head; your worktree is at
`27d8f47e` and is behind. Start at item 1 above. The four stakeholder agents and the tester
are in the desktop session; the cloud session did not continue them.
