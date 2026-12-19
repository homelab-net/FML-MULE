# Bench bugs, 2026-12-18

Found while a Raspberry Pi 4 was set up as the TAK host from an iPhone. Fix
them in the pull request that adds this file, one commit each, and tick them
here. No transcript is filed: these are bench notes, not `HARDWARE-VERIFIED`
evidence.

Pull request 333 already fixes the LoRa gateway's certificate access and the
installed commit reading `unknown`. Do not fix those again here.

## Order

| Done | ID | Bug | Why this order |
| --- | --- | --- | --- |
| [ ] | BB-1 | The clock goes back at every restart without internet | Wrong time breaks certificates and dates positions wrongly |
| [ ] | BB-2 | The status page hides a service that keeps failing | It hid a dead radio gateway |
| [ ] | BB-3 | The same password is accepted for the Wi-Fi and the administrator | Every participant gets the Wi-Fi password |
| [ ] | BB-4 | A refused host form loses what was typed | Costs time on a phone |
| [ ] | BB-5 | A mistyped setup address opens the OpenTAKServer login | Sends a new user to a login they do not have |

BB-3 and BB-4 change `ftx_setup.py`, which the setup page redesign (pull
request 332) rewrites. Do them after it merges, or on its branch.

## BB-1: the clock goes back at every restart without internet

- **Seen:** 16,032 s (4 h 27 min) slow after one restart and 17,107 s after the
  next. Both times the node started again at about 14:25 that day.
- **Cause, from the Pi's journal:** "System time advanced to timestamp on
  /var/lib/systemd/timesync/clock: Fri 2026-12-18 14:25:03 MST". systemd reads
  that file's time at start. The installer replaced `systemd-timesyncd` with
  chrony, so nothing updates the file any more.
- **Fix:** keep that file's time current, for example from the existing
  `ftx-clock` timer and at shutdown. Update it only while the clock is not
  behind the file, so that a wrong clock cannot pull it back. The clock must
  still show as unconfirmed after a start: the saved time is only a better
  guess, and a power cut still costs the time the node was off.
- **Proof:** unit tests for an advancing clock and a clock behind the file;
  then on a Pi, a restart with no internet that comes back within a few
  minutes of the real time.

## BB-2: the status page hides a service that keeps failing

- **Seen:** the gateway had failed and restarted more than 40 times while its
  row read `unknown`, the same as a service that is still starting.
- **Cause:** `unit_active` in `ftx_status.py` maps only some `systemctl
  is-active` answers. A unit waiting for its next automatic restart answers
  `activating`, which becomes `unknown`.
- **Fix:** report `bad` once a unit that is not active has restarted several
  times (`systemctl show -p NRestarts`). Keep `unknown` for a first start: the
  RAK4631 needs about 90 s after a restart.
- **Proof:** unit tests for a first start, a restart loop and a unit that
  recovered. A recovered unit must read `ok` although its count is not zero.

## BB-3: the same password is accepted for both

- **Cause:** nothing compares the two. `setup_host` and `set_ap_password` in
  `ftx_setup.py` each check only length and that both boxes match.
- **Fix:** refuse a match in both places: when the host is set up, and when the
  Wi-Fi password is changed later. Say which password each box is for and who
  gets it. Never log or show either one, and count a comparison with the
  administrator password against the existing sign-in limit if it uses
  OpenTAKServer's login.
- **Proof:** a unit test for each refusal, and for two different passwords
  being accepted.

## BB-4: a refused host form loses what was typed

- **Seen:** in Safari's engine at iPhone size, a short password emptied the
  exercise and Wi-Fi names. From its code, the redesign still does this:
  `host_form_page` takes the message but not the form.
- **Fix:** put back everything except the passwords, escaped, and open "More
  options" if something in it was filled in.
- **Proof:** a unit test that a refused form returns the names, escaped, and
  never a password.

## BB-5: a mistyped setup address opens the OpenTAKServer login

- **Seen:** `https://ots.ftx.lan/setupL` opened that login on a node still in
  setup mode, where nobody has an account. `/setup` without the last slash is
  correct: it redirects.
- **Cause:** `location /` in `nginx-ots.conf` answers every unknown path with
  the OpenTAKServer page.
- **Fix:** in setup mode, send `/` and unknown paths to `/setup/`. Leave the
  host's normal behaviour alone. This is the first step of routing people to
  the right page (backlog B-34, pull request 331).
- **Proof:** a render test for both modes; the API, `/setup/` and the map paths
  must not be redirected.

## Not a bug to fix here

- A host has no SSH over its Ethernet port, because that port carries
  batman-adv and has no address. Whether to add an administrator path is the
  Program Owner's decision.
- The RAK4631 stays silent for about 90 s after a Pi restart and then recovers.
  Cause unknown.
