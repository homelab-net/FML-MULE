# Bench bugs, 2026-12-21

Found while both nodes were taken from their current build to a clean setup and
run as participants and administrators would. It continues
[the first bench list](BENCH-BUGS-2026-12-18.md) from BB-64. These are bench
notes, not `HARDWARE-VERIFIED` evidence.

Severity: a **blocker** stops the exercise or loses people's data. A **serious**
bug costs a person or the administrator more than a few minutes, or misleads
them. A **minor** one is an annoyance.

| Done | ID | Severity | Bug |
| --- | --- | --- | --- |
| [x] | BB-64 | Serious | A node's log is lost at every restart |
| [x] | BB-90 | Blocker | Large maps make every takeover minutes longer |
| [x] | BB-91 | Minor | A takeover starts up to 15 s after the agreed silence |
| [x] | BB-92 | Minor | A new host makes its own radio certificate during the takeover |
| [ ] | BB-94 | Serious | A takeover spends 40 s waiting for things that need no wait |
| [x] | BB-65 | Serious | Phones wait longer than they need to for the new host after a takeover |
| [x] | BB-66 | Serious | A takeover the old host beats leaves a node stuck for good |
| [ ] | BB-67 | Serious | The check that repairs a cut-short takeover never starts |
| [x] | BB-68 | Serious | Both nodes started together after a takeover: the older host can win |
| [x] | BB-69 | Serious | One odd map tile ends the administrator's map download for good |
| [ ] | BB-70 | Minor | A node that loses power while going back to standby stays stuck |
| [x] | BB-71 | Minor | The Wi-Fi appears about a minute before the page opens |
| [ ] | BB-72 | Serious | A node can never join by radio |
| [x] | BB-73 | Minor | Someone who joins late never sees markers placed earlier |
| [x] | BB-74 | Serious | A phone that walked away from a node cannot join it again |
| [x] | BB-75 | Serious | Walking to another node drops TAK, for up to a minute |
| [ ] | BB-76 | Serious | The node's marker ignores a real iPhone |
| [ ] | BB-77 | Serious | The join page does not open by itself on an iPhone |
| [ ] | BB-78 | Serious | The administrator has no easy way to hand out the Wi-Fi password |
| [ ] | BB-79 | Serious | The browser map asks a person who has just joined to sign in |
| [ ] | BB-80 | Serious | A person's marker hides the node's |
| [ ] | BB-81 | Serious | Two phones can get the same address after one of them moves |
| [ ] | BB-82 | Serious | Places and notes in a shared mission do not reach the team |
| [x] | BB-83 | Serious | After one lost request, a phone changes address on every walk |
| [ ] | BB-84 | Serious | Someone who leaves the Wi-Fi with their own radio goes missing, then shows twice |
| [x] | BB-85 | Serious | An edited pin does not cross LoRa for half an hour |
| [x] | BB-86 | Serious | On a node cut off from the host, nothing says that TAK cannot work |
| [x] | BB-87 | Serious | The map goes blank when a person zooms in close |
| [x] | BB-89 | Blocker | A map download from the setup page can never finish |
| [x] | BB-88 | Serious | The join page shows its map buttons as code |
| [x] | BB-95 | Serious | After a restart without internet, the nodes' clocks stay minutes behind |
| [x] | BB-96 | Serious | The standby's questions load the host's TAK server |
| [x] | B-37 | Serious | A host whose start-up check fails leaves nobody serving |
| [ ] | BB-100 | Blocker | A person's own radio is on another frequency than the nodes |
| [x] | BB-97 | Serious | Someone who joins just before a takeover loses their account |
| [x] | BB-102 | Serious | Someone who drops out may still count as connected |
| [x] | BB-103 | Serious | For 4 minutes after a takeover, a second loss leaves nobody serving |
| [x] | BB-104 | Blocker | The old host comes back, and then neither node serves |
| [ ] | BB-105 | Serious | An iPhone that lost the Wi-Fi in a takeover did not come back by itself |
| [ ] | BB-106 | Serious | The after-action record and the server's web page show times hours off and call them UTC |
| [ ] | BB-107 | Serious | The guide's command for the offline rebuild kit fails on every node |
| [ ] | BB-108 | Blocker | A power cut during an install or a takeover can leave a node that never starts again |
| [ ] | BB-109 | Serious | The browser map has no map behind the people when there is no internet |
| [ ] | BB-110 | Serious | The browser map shows nobody until each phone next reports |
| [ ] | BB-117 | Minor | A phone shows the old blurred map beside the new sharp one |
| [x] | BB-118 | Minor | A direct message sent to someone away came twice |
| [x] | BB-119 | Serious | Ticked places did not count in the order of the sharper pictures |
| [x] | BB-120 | Blocker | An iPhone could raise an emergency over LoRa but not end it |
| [ ] | BB-121 | Blocker | The LoRa gateway stopped for three minutes, twice in one day |
| [ ] | BB-122 | Serious | A packet the gateway's radio refused was lost without a word |
| [x] | BB-130 | Serious | After joining, the page gave only the server steps: no map and no layers |
| [x] | BB-131 | Serious | A phone already on TAK was sent to the map, with no way to join |
| [x] | BB-132 | Minor | Going back to the join page after joining offered an empty form |
| [x] | BB-133 | Serious | A participant met OpenTAKServer's own sign-in page and could not join |
| [x] | BB-134 | Blocker | The radio page told iPhones to turn Read-Only Mode and the converter on |
| [x] | BB-135 | Serious | An iPhone by USB gave no internet on one node, and nothing said why |
| [x] | BB-136 | Minor | Two programs asked an iPhone on USB for an address |
| [x] | BB-137 | Serious | A message to someone away gave no sign that it waits |
| [ ] | BB-138 | Minor | Opening a contact with no place moved the map to 0, 0 |
| [x] | BB-140 | Serious | Old test clips stood in the TAK video list and looked live |
| [x] | BB-180 | Serious | Three radio tests ran nowhere |
| [x] | BB-181 | Serious | The failover twin stopped at its first heartbeat |
| [x] | BB-182 | Minor | The pinned Pillow had no wheel the arm64 check accepts |
| [ ] | BB-183 | Serious | The browser check still signed a participant in on OpenTAKServer's page |
| [x] | BB-184 | Minor | The "is away" answer stood at 0, 0 |
| [x] | BB-185 | Serious | Two builds of the browser map from one source made two archives |
| [x] | BB-186 | Minor | A teardown test read the real voice folder and failed when not root |
| [x] | BB-187 | Minor | The compiled browser check asked its anonymous question with a client that does not trust the node |
| [x] | BB-188 | Minor | A white team would be drawn black on the TAK-style browser map |
| [x] | BB-189 | Minor | Two checks of the TAK-style map broke on GitHub: a page script and the history smoke |
| [x] | BB-190 | Serious | An update gave the new browser map to the host only, so a takeover brought the old one back |
| [x] | BB-191 | Minor | The validation test could not tell which version a node runs |
| [x] | BB-192 | Minor | A switch on the setup page still showed its old state after it was pressed |
| [x] | BB-193 | Minor | The onboarding test called two correct refusals faults |
| [x] | BB-194 | Serious | A LoRa radio left at low power counted as set up |
| [x] | BB-195 | Blocking | On a fresh card the setup page never opened |
| [x] | BB-196 | Serious | The one-line install stopped while a fresh Debian updated itself |
| [x] | BB-197 | Minor | Places came without one of their lists |
| [x] | BB-198 | Minor | Operations knew no other MULE when a cable joins them |
| [x] | BB-199 | Serious | A power cut or Stop threw a map download away |
| [x] | BB-200 | Serious | After a start, a MULE's Wi-Fi may answer no names |
| [ ] | BB-93 | Minor | A starting point taken off the list may stay on an iPhone |
| [x] | BB-98 | Serious | An Android phone shows up under a name nobody knows |
| [ ] | BB-99 | Serious | The Android steps name a menu that ATAK does not have |
| [x] | BB-101 | Minor | After an update, the places page still shows the old steps |

A row is ticked once the fix has been retested on both nodes. One that only the host
runs, or that a phone shows, needs one node.

What each open row still needs (2026-12-27):

| Needs | Bugs |
| --- | --- |
| A real iPhone | BB-76, BB-77, BB-78, BB-79, BB-80, BB-82, BB-93, BB-105 |
| A person's own Meshtastic radio | BB-84, BB-100 |
| Power cut by hand during a role change | BB-67, BB-70, BB-108 |
| A good power supply on both nodes, then three takeovers onto mule 2 | BB-94 |
| A wiped node, so a spare SD card | BB-72 |
| A node with internet | BB-107 |
| Both nodes, and the browser map opened on a real iPhone | BB-109, BB-110 |
| The next rehearsal's record | BB-106 |
| Someone who has never used ATAK | BB-99 |
| Four hours or more and many phones; the lab test stands until then | BB-81 |

## BB-64: A node's log is lost at every restart

- **What the person saw:** nothing to read. The administrator asks why the last
  takeover took 8 minutes, and `journalctl` on both nodes begins at the last
  start.
- **Steps:** restart a node, then run `journalctl --list-boots`.
- **Evidence:** both nodes list one boot. Raspberry Pi OS ships
  `40-rpi-volatile-storage.conf` with `Storage=volatile`. A takeover and a
  step-down both end in a restart, so each erases its own record.
- **Fix:** `templates/journal.conf` keeps the log on the card, 200 MB at most.
  The end-of-exercise wipe already clears it.
- **Retested:** 2026-12-26, two Pi 4B: each lists 29 starts, and the log from three starts
  back can be read. The logs take 186 MB and 199 MB.

## BB-65: Phones wait longer than they need to for the new host

- **What the person saw:** no TAK server for 7 minutes 53 seconds after the host
  was lost (2026-12-20).
- **Evidence:** on pi-mule-2's start of 2026-12-21, the start-up check ran from
  26 s to 95 s after power-on. Its mesh radio joined at 39 s. A peer link formed
  within 1 s of both radios being on the mesh.
- **Cause:** the check asks for a full minute on every start. That minute is for
  a host that comes back unaware of another. A node that has just taken over got
  there only after 3 minutes of silence on both links.
- **Fix:** that one start asks for 15 s after its mesh radios have joined, and
  for a minute at most. If it is cut short, the next start asks for the minute.
  Every other start keeps the full minute, and the 3 minutes of silence are
  unchanged.
- **Second cause:** the configure step before that restart started
  OpenTAKServer's command-line tool four times, at 17.6 s each on a Pi 4. After
  a takeover, three of the four have nothing to do.
- **Second fix:** `install.sh` skips a step whose work is already there: the
  settings file, the database upgrade when the database holds the newest
  version, and the CA. Anything unclear runs the step as before.
- **Third fix:** the same configure step no longer restarts the message broker
  just before the whole node restarts (28 s), has systemd read every unit again
  for each one it enables (about fifteen times, 3 s each), or issues the gateway
  a certificate it already has (22 s).
- **Retest:** three takeovers in a row, timed from the loss of the host to a
  phone's reconnection.
- **Retested:** 2026-12-26, two Pi 4B, all the host's radios off, two emulated phones with
  ATAK. They were back after 307 and 321 s, 317 and 319 s, and 313 and 321 s, by
  themselves. That is over the 300 s wished for. In the first and third, where the start
  was timed, that was 77 to 92 s after the new host started. pi-mule-1 reported low
  voltage throughout.

## BB-66: A takeover the old host beats leaves a node stuck for good

- **What the person would see:** nothing at first, since the old host serves.
  When that host is lost later, nobody takes over.
- **Steps:** cut the host off for 3 minutes. While the standby restarts to take
  over, bring the host back so that it finishes its start-up check first.
- **Evidence:** read from the code (review of 2026-12-21). The new host's check
  finds the old one and takes no address, so its role change never closes. Every
  later check stops at "role change unresolved".
- **Fix:** a node beaten that way goes back to being the standby, with the old
  host's takeover number so that it accepts that host's heartbeats.
- **Retest:** the steps above on two nodes, then lose the host again.
- **Tried:** 2026-12-26, two Pi 4B, the host's radios off for 219 s. They were back 20 s
  before the standby decided, but the mesh was not. The standby started with the higher
  takeover number, so the old host stepped down and kept its records in a `split-` folder.
  One host was left and neither node was stuck. Phones used the old host for 2 min 24 s,
  then had no TAK for about a minute.
- **Retested:** the same day, on `6eceb77`, the second loss: the host's radios off for
  6 minutes. The other node took over, and both simulated phones were back 5 min 13 s
  after the cut. The old host came back as the standby by itself.

## BB-67: The check that repairs a cut-short takeover never starts

- **What the person would see:** no TAK server after a second failure. The
  standby lost power while it was restoring the host's copy and never tried
  again.
- **Evidence:** read from the code. BB-18 made `ftx_failover.py` release that
  hold, but its service had the same guard as the rest, which fails during any
  role change. The unit test called the function directly.
- **Fix:** the guard on this one service no longer stops it. The check makes the
  same test itself.
- **Found when it was tried, 2026-12-26 (`SIMULATED`, two virtual nodes):** the repair now
  started, but the standby then waited for good. It had forgotten that it had heard the
  host before the cut. A cut a little later, after the restore, left it at "role change
  unresolved".
- **Fix, second part:** the standby notes on its disk that a takeover has begun. After a
  power cut it goes back to standby, gives the host the full 180 s again on both paths, and
  takes over if the host is still silent.
- **Result (`SIMULATED`):** cut during the restore, it was the host 392 s after it had
  started again, with both accounts. Cut 2 s into the installer, 543 s.
- **Retest:** cut the standby's power during a restore, and see it take over.

## BB-68: Both nodes started together after a takeover: the older host can win

- **What the person would see:** after a night powered off, accounts and markers
  made since the takeover are missing.
- **Steps:** take over, change something, power both off, power both on.
- **Evidence:** read from the code. The old host never came back, so both nodes
  believe they are the host. Neither has its address yet, so neither answers
  the other's question. The first to finish wins, whatever its number. On
  pi-mule-2 the LoRa gateway started 23 s after the check had ended, so its
  "up" came too late to settle it.
- **Workaround:** start the node that was host last, wait for green, then start
  the other. The administrator card and the guide (section 10) say so.
- **Measured on two virtual nodes, 2026-12-22 (`SIMULATED`):** on the old version
  the result was worse than read from the code. Started together, neither node
  served in 2 of 2 tries (`10.77.0.1 did not come up on br0 after 2 tries`).
- **Fix:** each host now sends its takeover number to the other from before the
  start-up check (`ftx_peer.py`), and the lower number stands down.
- **Result (`SIMULATED`):** 10 of 10 joint starts, with one node 0, 5, 20 or 60 s
  ahead of the other, each node ahead at least once. The higher number always
  served, after 128 to 201 s, and two hosts never served at once. After another
  joint start the serving node was cut off, and the other took over in 295 s.
- **Retested:** 2026-12-26, two Pi 4B on `6eceb77`, three joint restarts, one together
  and two about 20 s apart, one each way. Before each, a takeover left both nodes
  believing they were the host. The higher number served all three times, with the
  account made since the takeover. Both simulated phones were back within 2 min 36 s
  of losing TAK.
- **Left:** these were restarts by software. Until a real power loss is tried (O-22),
  keep starting the last host first.

## BB-69: One odd map tile ends the administrator's map download for good

- **What the person would see:** "pull failed: mixed tile formats", part way
  through. Starting it again stops at the same tile, so the exercise has no
  photo map.
- **Evidence:** seen while building the exercise's own map with the same code.
  The USGS photo service answered one tile as PNG among 23,000 JPEGs, three
  times out of three. The picture itself is whole.
- **Fix:** such a tile is converted to the map's own format, with an image
  library every node already has.
- **Retested:** 2026-12-26, on a computer with the tool the node uses, zooms 10 to 16
  over the exercise area. Both maps finished with 38,727 tiles each (photos 1003 MB,
  topographic 514 MB). `validate`, which reads 50 of them, passed, and a separate look
  at all of them found only JPEG.

## BB-70: A node that loses power while going back to standby stays stuck

- **What the person would see:** one node serves nothing and never becomes the
  standby. The other node still serves.
- **Evidence:** read from the code (second review, 2026-12-21). The step back to
  standby clears its own mark before it finishes. A power cut in that minute
  leaves every later check at "role change unresolved".
- **Related:** updating a node that is stuck this way stops with "missing or
  changed role guard". Settle the role change first.
- **Fix:** the hold now names the start that began it (`ftx_replica.step_down_hold`). At
  the next start the 15 s check sees that the power failed in between, and finishes the
  step back to standby. A copy the first try had not finished is made again.
  Until then the node takes no address and says no takeover number, because its own can
  be the higher one and would make the other host step down too. It tries once in each
  start. If that fails, a person has to look.
- **A cut later in a takeover,** after the restore, also goes back to standby (BB-67).
  Once the install has finished, the node comes back as the host, and an old host that
  serves by then steps down.
- **Result (`SIMULATED`, 2026-12-26, two virtual nodes):** cut at the start of the step
  back, the old host was the standby 149 s after it had started again. The other node
  served throughout. Cut in the installer that makes it the standby, 157 s.
- **Tests:** `test_ftx_failover.py`, with the power cut at four points, and
  `test_ftx_peer.py`.
- **Retest:** cut the old host's power while it steps down. It comes back as the standby.

## BB-71: The Wi-Fi appears about a minute before the page opens

- **What the person saw:** joined the setup Wi-Fi at once, opened the page and
  got "can't connect".
- **Evidence:** pi-mule-2, first start in setup mode: Wi-Fi on at 26 s, page at
  81 s. The page waits for the TAK server to take its administrator password.
- **Fix:** the guide and the administrator card say to wait a minute and try again. The
  page cannot open sooner: until the TAK server has its own administrator password, it
  still has the published one.
- **Retest:** none on a node. It is a change of words.

## BB-72: A node can never join by radio

- **What the person saw:** "Looking for the TAK host. No answer yet", for as
  long as they waited, with the right join code.
- **Steps:** wipe a node, choose **Join a TAK host by radio**, type the code.
- **Evidence:** pi-mule-1. The mesh radio came up and went down 1 s later, in
  the same 3 ms as the end of the service that runs the page's requests.
  systemd ends everything such a service started. The tests called the function
  directly, so none had that service around it.
- **Workaround:** join by cable.
- **Fix:** the program that holds the radio has a service of its own.
- **Retest:** join by radio on a wiped node.

## BB-73: Someone who joins late never sees markers placed earlier

- **What the person saw:** two teams walked to a marker. The person who joined
  halfway saw both teams, and no marker.
- **Steps:** place a marker, wait a minute, then join with another phone.
- **Evidence:** synthetic phones on pi-mule-2. OpenTAKServer sends a phone only
  what happens after it connects; `ftx_presence.py` adds the people (BB-58), not
  the markers. The nodes' own markers are sent again every 30 s, so they do show.
- **Fix:** a phone that connects is sent the newest version of every point it has not had
  (`ftx_presence.show_points`, added 2026-12-22 for phones that were away). For a new phone
  that is every point shared with everyone, 300 at most.
- **Checked:** `lab_smoke.py`: a phone that joins later gets an edited note. `SIMULATED`.
- **Retested:** 2026-12-27, two Pi 4B on `77df314`. A marker was placed through
  pi-mule-2. After 60 s a phone that had never connected joined through pi-mule-1 and was
  sent the marker 6.0 s later. `SIMULATED` phones.

## BB-74: A phone that walked away from a node cannot join it again

- **What the person saw:** back at the first node, the phone lists "Winter FTX"
  at full strength and fails to join. Everyone else can.
- **Steps:** join one node, then the other, then the first again. It happens when
  the first node misses the phone's goodbye: 1 of 20 joins on the bench beside
  the nodes. Walking out of range should do it every time (not tried).
- **Evidence:** pi-mule-1 still listed the device as authorized 3 minutes after
  it had joined pi-mule-2, and refused it all that time. Its log showed no
  attempt. With that one entry removed the device joined in 1 s. Both nodes did
  it. `iw`'s inactive time never passed 31 s, so nothing timed the entry out, and
  the access point check (BB-42) reported "taking phones". One device was used,
  a USB adapter on a PC, not a phone. BB-42 may have been the same fault.
- **Fix:** `ftx_ap_left.py`, every 30 s with the access point check, removes a
  phone from which nothing more arrives if it is on another node, or if it stays
  silent for a minute and does not answer.
- **Workaround:** restart the node's Wi-Fi, or stay on the other node.
- **Retested:** 2026-12-26, two Pi 4B on `6eceb77`, read from their logs: each node dropped
  one device that no longer answered ("it does not answer"), and that device and a real
  iPhone joined both nodes again later the same day.

## BB-75: Walking to another node drops TAK, for up to a minute

- **What the person saw:** the phone joins the other node's Wi-Fi at once, but TAK
  and every page stay dead for 22 to 53 s on pi-mule-1. On pi-mule-2 it took a
  second. TAK has to connect again either way.
- **Steps:** use one node, then join the other, and ping it every second.
- **Evidence:** each node refused the address the other had given ("wrong
  address") and gave a new one. Refusals, and this computer's first answers, are
  broadcasts, which Wi-Fi sends once. Of 100 broadcasts from pi-mule-1, which
  shares channel 1 with a strong home network, 84 were answered, and 99 of 100
  from pi-mule-2 on channel 6. An answer sent directly worked at once.
- **Fix:** every node accepts the addresses that the other nodes gave out, so a
  phone keeps its own. New phones still get one from the node's own range
  (`templates/dnsmasq.conf`; tried first with scripted clients on dnsmasq 2.91).
- **Retested:** 2026-12-26, two Pi 4B on `6eceb77`: a real iPhone moved between the nodes
  three times and each accepted its one address, 10.77.2.71. Neither node refused an address
  all day. After the last move TAK was back within about 4 s.

## BB-76: The node's marker ignores a real iPhone

- **What the person saw:** connected in iTAK beside the node, and the node's
  marker stayed at its last test position. Found by the Program Owner.
- **Steps:** join with iTAK 27.2.1 on an iPhone and wait a minute.
- **Evidence:** the node heard the phone at -31 dBm, knew its TAK identity and had
  its position, with an accuracy of 9999999 (unknown). The gateway took that for
  "no position". The synthetic phones always gave an accuracy.
- **Fix:** only 0, 0 now means that a phone does not know where it is.

## BB-77: The join page does not open by itself on an iPhone

- **What the person saw:** joined the Wi-Fi on an iPhone (iOS 27.2.1), and nothing
  opened. Typing `go.ftx.lan` worked. Found by the Program Owner.
- **Evidence:** the node's web log has no request for Apple's check
  (`/hotspot-detect.html`) from that phone, so the node was never asked. The same
  person's iPhone did open the page on 2026-12-19.
- **Cause:** not known yet. **Workaround:** the QR code of BB-78 opens the page.

## BB-78: The administrator has no easy way to hand out the Wi-Fi password

- **What the person saw:** "getting the exercise code and wifi password was hard".
- **Evidence:** the setup page showed the exercise code, never the Wi-Fi password.
  Its QR code needed a phone already on the Wi-Fi.
- **Fix:** under People, **Show QR codes for the Wi-Fi and sign-up** opens one page
  to hold up or print. The first code joins the Wi-Fi. The second opens the join
  page with the exercise code filled in. Each code has its own white background: on
  a phone or laptop in dark mode a camera could not read it.

## BB-79: The browser map asks a person who has just joined to sign in

- **What the person saw:** joined, opened the browser map on the same phone, and
  got a sign-in form.
- **Evidence:** the password was on the page that gives the file, folded away, and
  nothing used it.
- **Fix:** that page signs its own browser in, and has a button for the map. A
  **Phone file** from the administrator has no password, so it does not. When
  someone else is still signed in there, it signs them out first; if it cannot, it
  says so.

## BB-80: A person's marker hides the node's

- **What the person saw:** six walkers and no node, though both nodes' markers
  were being sent. A marker of the same kind on an empty spot showed at once.
- **Evidence:** at 20:39 mule-2's place was exactly that of a walker's marker.
- **Fix:** a node is drawn 5 m east of its phone, and its remarks say so (Program
  Owner, 2026-12-21).

## BB-81: Two phones can get the same address after one of them moves

- **What the person would see:** TAK and the web pages stop and start on both
  phones, some hours after one walked to the other node.
- **Evidence:** dnsmasq 2.91, two servers with this build's ranges. A phone took an
  address from the first and kept it on the second (BB-75). Five hours later the
  first server's 4 hour lease had ended, and it gave the same address to a new
  phone. Its check for an address in use is a ping, which a sleeping phone does not
  answer.
- **Fix:** a lease lasts 45 days. In the same test the address was not given away
  again after 3 days and 60 more phones, nor when the clock was corrected forward
  by 30 days. A correction of 60 days would still end the leases. Two nodes cut
  off from each other gave 40 phones each no address in common.

## BB-82: Places and notes in a shared mission do not reach the team

- **What the person would see:** they add a place to a Data Sync mission, or change
  its note. Teammates in the mission get no place and no note.
- **Evidence:** 2026-12-21, one real iPhone (iTAK 2.12.3, build 651, iOS 27.2.1),
  OpenTAKServer 1.8.4 on a node, and a simulated second phone. iTAK sent each
  edited note by itself, within seconds. The server listed 10 items in the mission
  and linked none of the stored places to it, so the second phone got only a
  notice that something had changed, and nothing when it came back and asked. Asked
  for one place, the server gave the copy from before the edits. Removing an item
  from iTAK failed 9 times of 9 (HTTP 500).
- **Not shown:** what a second real iPhone does.
- **Fix:** `ftx_team_points.py`. iTAK sends an edit addressed to its own phone, which
  the server keeps to itself. For a place in the mission "Team points" only, the
  address is taken away, so everyone gets the new version and a late phone is sent
  it. A note on anything else stays private until its author sends it (Program Owner,
  2026-12-22). Removing a place, leaving a mission and deleting one no longer fail.
  These edits stay off LoRa. With no such mission, nothing changes.
- **Result:** with OpenTAKServer 1.8.4 on a virtual node and simulated phones, all 10
  checks of `lab_smoke.py` pass (2026-12-22). The run also found that a mission could
  not be deleted (HTTP 500) while tied to its group; fixed in the same patch.
- **Not built:** making that mission and joining people to it. It waits for owner test
  O-25, which shows how many taps joining takes.
- **Retest:** with a real iPhone in the mission, change a note without Send. It is on a
  second phone within 10 s, 5 times of 5, and an edit of a private place is on none.

## B-37: A host whose start-up check fails leaves nobody serving

- **What the person would see:** no TAK server, and no takeover either.
- **Evidence:** read from the code on 2026-12-21, partly reproduced in the code
  hunt. The host took no address but its LoRa gateway still sent "up", so the
  standby waited.
- **Fix:** while the start-up check has failed, whether it said no, crashed or
  ran out of time, the gateway says nothing. It still speaks while the check
  runs: an older host starting at the same moment steps down on hearing it.
- **Retested:** 2026-12-26, two Pi 4B on `6eceb77`: the check made to fail once on the
  host. The standby took over, and both simulated phones were back 5 min 6 s after they
  lost TAK. The failed node came back as the standby by itself.

## BB-83: After one lost request, a phone changes address on every walk

- **What the person would see:** TAK stops for up to half a minute each time they
  walk to the other node, for the rest of the exercise.
- **Evidence:** both real nodes, a PC's Wi-Fi as the phone. The PC had a record of
  10.77.1.136 on one node and 10.77.2.136 on the other. Each time it arrived,
  dnsmasq answered "wrong address" and gave it the other one, and its connection
  ended. Repeated with two dnsmasq 2.91 servers: a phone whose request is lost once
  asks as a new phone, gets a second address, and is then refused on its return.
- **Cause:** dnsmasq refuses any address but the one in its own record, and BB-81's
  45 day lease would have kept both records for the whole exercise.
- **Fix:** `ftx_leases.py`: the nodes compare records, and the node with the older
  one drops it.
- **Retested:** 2026-12-26, two Pi 4B on `6eceb77`: no address was refused on either node
  all day, and one iPhone kept one address on both through three moves. The nodes' record
  keepers ran throughout.

## BB-84: Someone who leaves the Wi-Fi with their own radio goes missing, then shows twice

- **What the team would see:** the person's marker stops for up to 10 minutes, then
  a second marker appears beside the old one.
- **Evidence:** read from the gateway, then shown in unit tests. Not seen on radios.
- **Cause:** for 10 minutes the gateway took the radio's position for an echo of the
  one it had sent. After that it gave the radio a second identity, because the
  person's own still counted as a phone on this server.
- **Fix:** a person counts as on the Wi-Fi only while their phone was heard there in
  the last 2 minutes. After that their radio speaks for them, as one marker. The
  cost: someone with the channel key could pose as a person who is off the Wi-Fi.
- **Retest:** leave the Wi-Fi with a radio. The first radio position arrives within 3
  minutes and there is one marker throughout, also after coming back.

## BB-85: An edited pin does not cross LoRa for half an hour

- **What the team would see:** a changed note or place stays old on the other side,
  with no message to the sender. A pin over the airtime limit was lost for good.
- **Evidence:** read from the gateway, then shown in unit tests, both ways.
- **Cause:** a pin was a repeat if its identity had been seen in the last 30 minutes,
  whatever it said.
- **Fix:** it is a repeat only if its content is the same. A pin over the limit waits
  up to 30 minutes, and only its newest version is sent.
- **Retest:** a pin with a note, then an edit, crosses each way 5 times of 5, once each.
- **Retested:** 2026-12-22, two Pi 4B, the run recorded under BB-100: 5 pins with a note,
  and an edit of each, crossed 10 of 10 each way.

## BB-86: On a node cut off from the host, nothing says that TAK cannot work

- **What the person would see:** good Wi-Fi and a TAK server that never comes back.
  The card told them to stay put.
- **Evidence:** read from `ftx_failover.py`. With both IP links down and the host still
  heard on LoRa, the standby rightly does not take over, so its phones have no server.
- **Fix:** the node's status page says "Cut off from the host, LoRa only", and the card
  says to move or use a radio. A TAK server of its own for such a node waits until
  after the exercise, because it would risk two hosts.
- **Retested:** 2026-12-26, two Pi 4B on `6eceb77`, both links cut for 170 s with LoRa on.
  Within 31 s the page said "Cut off from the host, LoRa only", and that TAK does not work
  on this Wi-Fi now. The row was gone 6 s after the links were started again.

## BB-93: A starting point taken off the list may stay on an iPhone

- **Evidence:** 2026-12-22: iTAK 2.12.3 seemed to keep points that this server had
  told it to remove. Not confirmed.
- **Suspected cause:** the message lacked the `__forcedelete` mark that a TAK app
  sends when a person deletes something for everyone.
- **Fix:** the server now sends that form. It still has to be seen working on an
  iPhone.

## BB-87: The map goes blank when a person zooms in close

- **What the person saw:** satellite and topographic maps from a node work in iTAK,
  then turn into an empty grid at close zoom. Pinching to zoom was also hard. Found
  by the Program Owner, 2026-12-22, iTAK 2.12.3.
- **Evidence:** the node's web log has 359 tile requests from that iPhone, zooms 14
  to 16 and none deeper. Both bench maps are stored to zoom 16.
- **Cause:** the map source named zoom 16 as the deepest, so iTAK asked for nothing
  past it and drew nothing.
- **Fix:** the source names up to 5 zooms more, and `ftx_closeup.py` enlarges the
  deepest stored tile for them. Whether this also makes pinching easier is not
  known.
- **Retest, same day, same iPhone:** the map draws at the 75 ft scale after a few
  seconds, and looks poor, as each stored pixel is about 1.9 m. Closer photos are the
  cure for that.
- **Found with it:** a map with closer photos in some places only would have had
  blank squares beside them. Martin answers a gap inside a map with an empty 204,
  not a 404. Zooms 14 and up now all go through `ftx_closeup.py`, which passes on the
  stored tiles and fills the gaps.

## BB-88: The join page shows its map buttons as code

- **What the person saw:** `<h2>Add the maps</h2> <p>...` as text on the join page,
  and no button to tap. Found by the Program Owner, 2026-12-22, on an iPhone.
- **Cause:** the page builder escapes every value except those listed as HTML
  already. The map steps, added on 2026-12-20, were not listed. The unit test
  checked the steps alone, and `onboarding_run.py` took "no button" for "no maps".
- **Fix:** they are listed, and both tests look at the finished page.
- **Retested:** 2026-12-26, two Pi 4B on `6eceb77`: the join page served by each node holds
  no escaped tags.

## BB-89: A map download from the setup page can never finish

- **What the person would see:** hours of download, then "tiles failed to download.
  Start the pull again", every time, and no map installed.
- **Evidence:** 2026-12-22, 6 tiles at each of zooms 16 to 19 from both USGS services:
  every one at 16 came, every one at 17, 18 and 19 answered 404. The services say
  they are visible to 1:9,028, which is zoom 16. The page asked for 18 by default. Not
  run on a node.
- **Cause:** zoom 18 was chosen before the servers could be reached from the bench.
- **Fix:** the page starts at 16 and refuses more. Closer photos come from
  `tools/ftx-map-photos.py`, on a computer.
- **Retested:** 2026-12-26, the whole exercise area at zooms 10 to 16 with the tool the
  page runs, on a computer: 38,727 tiles from each service. One topographic tile
  failed in the first run, and a second start fetched only that one. Not run from the
  page on a node.

## BB-95: After a restart without internet, the nodes' clocks stay minutes behind

- **What the person would see:** points and messages with the wrong time, and nodes
  whose status pages disagree about it.
- **Evidence:** two Pi 4B, 2026-12-22, two simulated phones. After a takeover the new
  host was about a minute slow and logged "phones disagree (2 agree)" until its next
  restart 6 minutes after its start. That restart made it 140 s slow. The phones then
  corrected it 212 s after its start, and the other node was still 140 s behind 80 s
  later, saying "no selectable sources".
- **Cause, host:** its own LoRa gateway counted as a third phone. The gateway
  connected again, and the TAK server sent it its own marker, with the host's own
  wrong time. The server also repeats the last position of people who are away.
- **Cause, other node:** chrony had already followed the slow host. When the host
  jumped, chrony took it for a bad source and refused it.
- **Fix:** a gateway is not a phone. One old position does not outvote phones that keep
  reporting. A node that chrony has stuck behind its host drops its old readings, once
  a minute: the same command by hand brought it right in 4 s.
- **Not changed:** each restart without internet still starts about a minute behind,
  until a phone connects. A Pi 4 has no clock battery. The other node also follows a
  host that is further behind than itself until then: 30 s back in this run.
- **Retested:** 2026-12-27, two Pi 4B on `0c61ce3`, restarted without internet and left
  with no phone: both ran about 375 s slow. One ATAK 5.5.1.8 then connected. The host was
  corrected 87 s after ATAK opened, and logged "set from one phone". The other node
  followed at 146 s, and was 1.0 s off. `SIMULATED` phone, on an Android 15 emulator.
- **Again (`SIMULATED`), 2026-12-29:** two virtual nodes with no clock battery and no
  internet ran 249 s slow. One simulated phone brought the host within 1 s after 80 s, and
  the other node followed by 129 s. They have no radio, so the LoRa program's own clock
  code (`note_clock`) ran beside its stand-in.
- **Still true:** until a phone connects, the clocks stay as far behind as the restart
  left them. The setup page's Clock check sets the host from the administrator's phone.

## BB-90: Large maps make every takeover minutes longer

- **What the person would see:** no TAK server for far longer than the 5 minutes the
  exercise plans for.
- **Evidence:** 2026-12-22, real nodes, 1.5 GB of maps: TAK came back 353 s after the
  host went silent. 37 s of it was `install.sh` writing the map list. Reading the same
  two maps whole took 44 s on the other Pi 4, about 30 s for each GB, so 20 GB would
  add about 10 minutes.
- **Cause:** `ftx_setup.py manifest` read every map whole for its SHA-256 each time a
  node was configured, although no map had changed.
- **Fix:** the list keeps each map's size and time of last change, and a map is read
  again only when one of them differs.
- **Not covered:** the first configuration after this change, or after a new map,
  still reads each new map once.
- **Retested:** 2026-12-26, two Pi 4B with 1.5 GB of maps: in the last takeover onto each
  node, the installer's whole "render configuration" step, which writes the map list, took
  6 s and 3 s. Writing the list alone had taken 37 s.

## BB-91: A takeover starts up to 15 s after the agreed silence

- **Cause:** the standby checks every 15 s. When the 3 minutes ran out just after a
  check, nothing happened until the next one.
- **Fix:** a check that finds the silence ending before the next one waits for that
  moment, asks the host again and decides then. The 3 minutes are not shortened.
- **Retested:** 2026-12-26, two Pi 4B: ten takeovers, six onto one node and four onto the
  other. Each log says the host had been silent on HaLow for 180 s.

## BB-92: A new host makes its own radio certificate during the takeover

- **Evidence:** 2026-12-22, real nodes: `install.sh` spent 11 s on it, and the
  certificate's time falls inside the takeover.
- **Fix:** the host makes the standby's (`gw_mule_2`) with its own, and the standby's
  copy already carries the host's CA directory. A standby with another name still
  makes its own.
- **Security:** nothing new is exposed. That copy already holds the CA key.
- **Retested:** 2026-12-26, two Pi 4B: after ten takeovers both gateway certificates on both
  nodes still date from 2026-12-21 and 2026-12-22.

## BB-94: A takeover spends 40 s waiting for things that need no wait

- **Seen:** a real takeover with BB-90 to BB-92 fixed took 329 s from the cut, over the
  300 s limit (2026-12-22, two Pi 4B). The 3 minutes of silence are 180 s of it.
- **Where the time went, and the fix:**
  - The standby asked the host only every 15 s, so the silence began up to 15 s late.
    It now asks every 3 s while the host answers, on the web port (BB-96).
  - The installer loaded all of OpenTAKServer to find its folder, 9 s. It looks it up.
  - Stopping the message broker held the restart for 8 s. It stops while the rest is
    written.
  - The mesh radio looked round every channel before it joined its own, 10 s. It now
    looks on its own channel only.
  - A radio that had joined waited for a 10 s timer before it carried traffic. The
    start-up check asks for it at once.
  - cloud-init ran at every start, before the network, 4 s. It is switched off after
    the first set-up.
  - The installer loaded OpenTAKServer to patch it again, 5 to 9 s. It is skipped while
    a checksum of the patcher and of every file it patched still matches.
  - The start-up check asked for 15 s, and then networkd asked again for 4 to 7 s before
    it gave the address (RFC 5227). The second asking now counts towards the 15 s.
  - Phones wait for one of seven services that load at once. It gets the processor first.
- **Not changed:** the 3 minutes of silence, and the 15 s in which a new host asks
  whether another one answers.
- **Tests:** `test_ftx_failover.py`, `test_ftx_render.py`, `ftx_install_restart.bats`.
- **Results (2026-12-22, two Pi 4B, one run each):** with the first six fixes, 277 s when
  mule 1 took over and 315 s when mule 2 did, which is over the limit. Mule 2 reports low
  voltage and starts more slowly. Two simulated phones came back by themselves after 317
  and 320 s. A point sent a minute before the cut was lost: it was newer than the last copy.
- **Results with all nine fixes (same day, same nodes):** 269 s twice when mule 1 took
  over, 298 s when mule 2 did. All are inside the limit. Accounts and points in the last
  copy were kept each time, and a point sent a minute before the cut was lost each time.
- **Result with the BB-96 fix (same day):** 307 s when mule 2 took over, over the limit.
  Phones came back after 309 and 313 s. It spent about 30 s deciding and writing its new
  files, 25 s restarting and 73 s starting, with its supply still reported as low.
- **Two more fixes after that run:** the last question to the host started when the 3
  minutes were over, and its answer took up to 5 s. It now starts early, so that the answer
  is in when they end, and an answer still starts the 3 minutes again. A check that found
  exactly 0 s left was put off by 15 s.
- **Measured and left alone:** writing the configuration took 7 s of that takeover, and
  3.5 s on the same node when idle. Preparing it ahead would save less than 5 s with a good
  supply, for files that could be out of date. The network files are now written by one
  process instead of 13, which saves 1 s.
- **Result with those fixes (same day):** 269 s when mule 1 took over. Two virtual phones
  with ATAK came back after 281 s, and a joint restart took 191 s. Mule 2 is untested.
- **Looked for more waits (2026-12-26, logs of a takeover onto mule 2 and of a start of
  mule 1):** none of more than 2 s is left between the decision and the web server. From
  the first restore step to the restart took 31 s: 14 s for the database and 15 s for the
  installer. After the restart, OpenTAKServer needs 33 s to load and about 18 s to check
  its database and passwords. All of that is work, not waiting.
- **Still to check:** three takeovers onto mule 2 with a good power supply.

## BB-96: The standby's questions load the host's TAK server

- **What the person would see:** a slower TAK server on the host, for no visible reason.
- **Evidence:** 2026-12-22, two Pi 4B. OpenTAKServer starts a process for each connection
  to its TAK port, also one that closes at once. With about 80 of these a minute, 20 of
  them from the first BB-94 fix and most of the rest from a bench tool, up to 32 such
  processes were open on mule 2, which reports low voltage. The load reached 90, the TAK
  server stopped answering, and the self-repair restarted it. The web pages were down
  for 39 s. With the bench tool stopped, the load fell below 3.
- **Fix:** between its 15 s checks, the standby asks the host's web port, which starts
  nothing. If that is silent, a whole check asks the TAK port before any silence counts.
- **Affects BB-94's results:** the bench tool ran during those takeovers, so they may have
  been faster without it.
- **Not changed:** anyone on the Wi-Fi can load the TAK server the same way.
- **Retested:** 2026-12-26, two Pi 4B on `6eceb77`: the host's web log shows 5,172 requests
  from the standby, and the TAK server had 5 processes open. There were up to 32 when this
  was found.

## BB-98: An Android phone shows up under a name nobody knows

- **Seen:** a person joined as `ccdroid1`. ATAK 5.5.1.8 connected, but the map and the
  server's list showed the name ATAK had picked for itself at its first start.
- **Cause:** the file OpenTAKServer makes has no callsign for ATAK.
- **Fixed:** the node adds the person's callsign to ATAK's settings in that file
  (`ftx_person.for_atak`).
- **Limit:** ATAK ignores a second import of the same package, so someone who joined
  before this fix sets the name in ATAK's own settings.
- **Retest:** join with a new Android phone. The team sees the callsign typed on the
  join page.
- **Retested:** 2026-12-26, a Pi 4B on `6eceb77`: two people who joined with ATAK 5.5.1.8
  are listed under the names they typed. `SIMULATED` phones: Android emulators.

## BB-99: The Android steps name a menu that ATAK does not have

- **Seen:** the page and the card said "Import Manager". In ATAK 5.5.1.8 the tool is
  called "Import", sits low in a long menu, and opens at the top of the phone's
  storage, not in Downloads.
- **Tried:** the browser's **Open** button. For a `.zip`, Android finds no app. For a
  `.dpk`, ATAK opens and then drops the file.
- **Fixed:** the steps now share the file to ATAK from Chrome's Downloads list. On a
  clean ATAK that connected the phone, named it and added both maps. `SIMULATED`:
  Android 15 emulator, one version of ATAK and Chrome.
- **Shorter way, 2026-12-27:** two buttons on the person's page open ATAK and import by
  themselves (`tak://` links); the Downloads way stays below them. A clean ATAK refuses
  the person's file until it trusts this host, so the first button brings the public
  certificate (`ftx_trust.py`). Seen working from the card's code to **You are in**, with
  an ATAK that had never been opened. `SIMULATED`: the same versions, a virtual host.
- **Retest:** a person who has not used ATAK joins from the card, unaided.

## BB-101: After an update, the places page still shows the old steps

- **What the person saw:** the Android steps on the places page named "Import Manager",
  a day after that was corrected (BB-99).
- **Evidence:** 2026-12-22, a Pi 4B updated to the corrected version, read in Chrome on an
  Android emulator.
- **Cause:** the page is written when places arrive, and an update left it alone.
- **Fix:** every update writes the page again from the list beside it. It also says to
  tap **Keep** when Chrome warns that the file cannot be downloaded securely: this page
  is plain HTTP, and Chrome warned for `places.zip`.
- **Retested:** 2026-12-26, a Pi 4B that had places before its updates: the page has the
  new Android steps and no "Import Manager".

## BB-100: A person's own radio is on another frequency than the nodes

- **What the person would see:** they scan the channel QR code, the app shows the right
  channel, and nobody hears them.
- **Evidence:** 2026-12-22, two Pi 4B, one radio each, firmware 2.7.26. Both nodes'
  radios had frequency slot 20 set, from earlier bench work: 906.875 MHz, which the
  public mesh uses. The QR code names no slot. A radio with none takes it from the
  channel's name, which here gives slot 9, 904.125 MHz. Read from the radios and from
  the firmware's source. No third radio was tried.
- **Cause:** `ftx_radio.py` did not set or check the slot. LoRa tests passed because both
  nodes had the same old setting.
- **Fix:** every radio this sets up, and the QR code, use slot 72, 919.875 MHz. A radio on
  another slot, or with an exact frequency or offset set, is reported and set again.
  Since 2026-12-25 it is slot 20, 906.875 MHz, on purpose (Program Owner).
- **Checked:** 2026-12-22, two Pi 4B on slot 72: 5 pins with a note and an edit of each
  crossed 10 of 10 each way. One node's radio stood in for a phone's own.
  In 30 minutes one node heard the other's radio throughout (50 packets) and no public
  radio.
- **Retest:** a phone's own radio, set up from the QR code only, is heard by a node and
  hears it.

## BB-97: Someone who joins just before a takeover loses their account

- **What the person would see:** they joined, saw the map, and minutes later their app
  cannot connect. The new host has never heard of them.
- **Evidence:** the code, 2026-12-22. The host writes a copy every 5 minutes, and at once
  after a block or a new Wi-Fi password, but not after someone joins.
- **Fix:** a new account or a new phone file asks for a copy. `ftx-join-copy.path` starts
  it, 5 s later, so that a group joining together costs one copy. Someone who joins while
  a copy is being made gets another. The standby looks for a new copy every 30 s.
- **Not covered:** a host lost in the first minute or so after someone joined, before the
  standby has fetched the copy.
- **Tests:** `test_ftx_setup.py`, `test_ftx_render.py`.
- **Retest:** on two nodes, join, wait 1 minute, cut the host. The person connects to the
  new host.
- **Retested:** 2026-12-26, two Pi 4B, twice, once in each direction, with all the host's
  radios off. The person's file (a simulated phone) was accepted by the new host. The same
  check refused an account that had been deleted.

## BB-102: Someone who drops out may still count as connected

- **What the person would see:** a teammate who has gone stays on the map without the
  notice that they left, and for up to 10 minutes someone who joins is shown them too.
- **Evidence:** 2026-12-22, a Pi 4B, 20 simulated phones that all disconnected within a
  second: 12 stayed "Connected" in the server's list. After the host restarted, the
  radios sent their old positions out over LoRa.
- **Cause:** when a write to a phone failed, OpenTAKServer closed the session on the
  message broker's own thread. The link was already dead, so closing it raised an error
  that ended the broker connection before anyone was told.
- **Fix:** that thread now only hangs up. The thread that reads from the phone sees the
  end and closes the session, as it does for any other phone (`ftx_channel.hang_up`).
- **Checked:** 2026-12-23, a Pi 4B, 20 simulated phones leaving in the same second, half
  of them without closing, three times: all 60 were "Disconnected" within 15 s. At least
  14 writes failed as they left, and no broker connection was lost (17 before).

## BB-103: For 4 minutes after a takeover, a second loss leaves nobody serving

- **What the person would see:** TAK is back after a takeover. The new host is lost too,
  and nobody takes over.
- **Evidence:** two Pi 4B, 2026-12-26. The old host came back as the standby and the new
  host was cut off 3.5 minutes later. The standby said "check the active host and fetch a
  matching standby copy" until the host returned.
- **Cause:** the standby's first fetch was 4 minutes after its start. Until then it held
  its own copy, with the old takeover number, which it must not use.
- **Fix:** the first fetch is 30 s after the start (`units/ftx-replica-pull.timer`).
- **What was left (bench, 2026-12-26):** the new host wrote its first copy 3 minutes after
  its start, and refused the standby until then ("403 Forbidden"). The timer is
  now 100 s. A second loss before the standby has that copy
  still leaves nobody serving until a host returns. By the timers that is a little over 2
  minutes from the new host's start, plus the transfer, and longer if the old host is not
  back by then.
- **Test:** `test_ftx_render.py`.
- **Retested:** 2026-12-26, two Pi 4B on `6eceb77`: the new host cut off when the old one
  had been up for 125 s as the standby. It held the copy and took over, and both simulated
  phones were back within 5 min 36 s of the cut. When the lost host's link returned, they
  were off TAK for up to 35 s more (BB-104).

## BB-104: The old host comes back, and then neither node serves

- **What the person would see:** TAK works again after a takeover. When the old host comes
  back into range, TAK stops on every phone and stays stopped.
- **Evidence:** two Pi 4B, 2026-12-26. pi-mule-1 had taken over with number 11. As
  pi-mule-2's radios returned, pi-mule-1 logged "Dropping address 10.77.0.1,
  as an address conflict was detected". pi-mule-2 then stepped down, as it should. Two
  minutes later neither node had the address. The same test had passed 20 minutes before.
- **Cause:** for some seconds both nodes hold the address. networkd defends an address
  once; at the second claim it gives it up for good (RFC 5227, section 2.4). The new host
  went on saying "up" on LoRa, so the standby waited.
- **Fix:** the host's 15 s check (`ftx_failover.keep_address`) sees that its address is
  gone and runs the start-up check again: it waits for the older host to step down, then
  takes the address. While it cannot, it says nothing on LoRa, so the standby takes over.
- **Until then:** restart the node that was host last.
- **Tests:** `test_ftx_failover.py`. Also `SIMULATED` on Debian 13 with systemd 257, the same
  as the nodes (`host-gate-networkd-2026-12-26.json`): networkd dropped the address with
  the same message, did not take it back by itself, and the check did.
- **Retest:** three takeovers on two nodes. Each time the old host's radios come back
  while the new one serves, and the phones stay connected or are back within a minute.
- **Retested:** 2026-12-26, two Pi 4B, three in a row. In the second, networkd dropped the
  new host's address with the same message, and the host had it back after 38 s by its own
  log. The phones were seen off TAK at 12:00:27 and back at 12:00:55. In the other two the
  new host kept its address.

## BB-105: An iPhone that lost the Wi-Fi in a takeover did not come back by itself

- **What the person would see:** TAK stops at a takeover and stays stopped, although the
  other phones are back.
- **Evidence:** a real iPhone with iTAK, 2026-12-26, two Pi 4B on `6eceb77`. The host's
  radios went off at 18:30:55. The phone was on the other node's Wi-Fi 4 s later. It was
  dropped at 18:34:49, as that node restarted to take over, and came back at 19:13:19,
  38 minutes later. TAK then connected within about 8 s with the file it already had.
  Its owner says it left by itself because the Wi-Fi has no internet. Simulated phones
  cannot show this: their computer joins the Wi-Fi again for them.
- **Cause:** not known. The node answers the iPhone's own internet test as Apple's
  server does, but the web logs both nodes still hold show no such request from this
  phone (see BB-77). A VPN was running on it, and most of its traffic went to the VPN's
  servers. That the VPN keeps iOS from making the test is a guess, not yet tried.
- **Until then:** after an outage, look at Settings, Wi-Fi and join the exercise Wi-Fi
  again.
- **Retest:** first join with the VPN off and see whether the page opens by itself and the
  phone stays. Then the same takeover, with **Auto-Join** off for every other network in
  reach.

## BB-106: The after-action record and the server's web page show times hours off

- **What the person would see:** in the exercise record, everything happened 7 hours
  before it did (in Colorado in winter), marked as UTC. OpenTAKServer's own web page is
  off by the same amount.
- **Evidence:** pi-mule-1 on `6eceb77`, 2026-12-26. A chat message sent at 03:17 UTC was
  exported as `20:17:14Z`. At 03:29 UTC the server's web API gave the newest position as
  `20:29:16Z`. The lab machine that tested the record runs in UTC, so nothing showed.
- **Cause:** OpenTAKServer hands PostgreSQL times in UTC, for columns that hold no time
  zone. PostgreSQL turns them into its own time zone, which it takes from the node.
- **Not affected:** delivery of positions, chat and pins, and what a phone that joins late
  is sent. Those compare two times that were turned the same way.
- **Fix, the record:** `ftx_record.py` turns the times back to UTC. Tried on PostgreSQL 16
  set to Denver, UTC and Tokyo, and on the host's 83,360 positions and 3,623 messages: the
  newest position then matched the clock.
- **Open, the web page:** setting PostgreSQL itself to UTC at install would correct it.
  Times already stored would then be read wrongly, so do it on a new install or an empty
  database, never during an exercise. The browser map's limit on how often a person can
  check in has the same mistake: west of UTC it does not limit, and east of it a person
  could be refused for hours (read in the code, not tried).
- **Retest:** after the next rehearsal, compare the record with a message sent at a known
  time.

## BB-107: The guide's command for the offline rebuild kit fails on every node

- **What the person would see:** at the freeze, `ftx_freeze.py kit` downloads for minutes
  and then stops with a Python error. There is no kit.
- **Evidence:** both Pi 4B on `6eceb77`, 2026-12-26: `git bundle` in `/opt/fml-ftx/repo`
  says "not a git repository". In `/opt/fml-ftx/src` it works, and that copy is at the
  commit the node runs.
- **Cause:** the guide ran the tool from `repo`, where `install.sh` copies the files without
  their history. The arm64 job on GitHub runs it from a checkout, so it passed there.
- **Fix:** the guide names `src`. Run from anywhere without the history, the tool now stops
  before it downloads anything and says where to run it.
- **Retest:** make the kit on a Pi with the guide's own command.

## BB-108: A power cut during an install or a takeover can leave a node that never starts again

- **What the person would see:** a node loses power while it is updated or changes roles.
  Afterwards it has no TAK server and does not become the standby, however long they wait.
- **Evidence:** two virtual nodes, 2026-12-27 (`SIMULATED`). The standby's power was cut 2 s
  into the installer of a takeover. After 20 minutes it still served nothing. Dozens of its
  files were empty, among them `node.json` and the units that repair a cut role change.
  `secrets.env` was partly zeros, so installing again by hand was refused too.
- **Cause:** the installer wrote its files in place. The new content waits in memory for
  some seconds, and a power cut in that time loses it.
- **Fix:** each file is written beside its place, flushed to the card and then renamed, so a
  cut leaves the old one or the new one. The files with passwords are handled the same way,
  and only when something in them changes. An update flushes the node's copy of the
  software before it is used.
- **Tests:** `test_ftx_durable.py`, `ftx_install_restart.bats`.
- **Result (`SIMULATED`):** the same cut again, and the node was the host by itself after
  543 s. Two more cuts in the installer, one in a takeover and one in a step back,
  also ended with one host and one standby, after 155 and 157 s.
- **Again (`SIMULATED`), 2026-12-29:** seven more cuts on two virtual nodes, two while the
  standby was updated (2 and 15 s in), two of both nodes while they started, two in a
  takeover (3 and 25 s in) and one of both at once. Each ended with one host and one
  standby by itself, 24 to 157 s after the power was back.
- **Left:** files that packages install, and a card that is itself damaged by the cut. Do
  not unplug a node that is updating or changing roles.
- **Retest:** with the cuts of BB-67 and BB-70, on a Pi.

## BB-109: The browser map has no map behind the people when there is no internet

Found on 2026-12-27. Both Pis had OpenTAKServer's own web pages, which take their
background from openstreetmap.org. On a virtual node with no internet the browser map
was an empty gray page. The version that uses the node's maps existed, but `install.sh`
installed it only when somebody supplied the archive by hand, and nobody had. It also
had two faults of its own: on a phone it opened zoomed out past the map's first level,
where it was gray again, and one of its buttons was drawn over the others.

Fixed: `install.sh` installs the map with this node's maps by default, from a build
pinned by its SHA-256. The map opens at, and stays within, the levels installed.
A takeover or a change of settings with no internet keeps the pages already there.

`SIMULATED`: a virtual node with no internet and maps of Colorado Springs, Chromium as
an iPhone 13 (light, dark, upright and sideways) and as a 1440 by 900 laptop. Not seen
on a real phone.

## BB-110: The browser map shows nobody until each phone next reports

Found on 2026-12-27 while fixing BB-109. OpenTAKServer 1.8.4 answers the map's request
with every device but no position for any of them (`EUD.py`, `to_json`: `"last_point":
None`, "since it can cause a huge overhead"). A map just opened was empty, and a person
who had dropped off never appeared.

Fixed: the node answers `/api/ftx/browser/last-positions` with each device's latest
position among the newest 20,000 stored, and the map says how old each one is.
pi-mule-1 held 108,036 positions from six days, so the search has a limit.

`SIMULATED`, as BB-109: 16 people who had disconnected were drawn at once, "10 min ago"
and "7 h ago" beside their names.

## BB-111: Phones connect slowly and chat is late once the host has a long history

- **Seen:** 2026-12-27, pi-mule-1, `SIMULATED` phones, its clock held at 600 MHz by low
  voltage. With 10 phones, 80 of 89 chat deliveries took over 15 s.
- **Causes:** (1) OpenTAKServer 1.8.4 has no index on its message history (`cot`) but the
  row number, and each phone that connects has all of it read several times; the host held
  118,853 messages. The longest search is ours (`ftx_presence.py`, `_missed_points`).
  (2) Each phone's process loaded modules and prepared queries from nothing: 4.0 s of
  processor time. (3) The nodes' port checks each cost the same start, 1.6 s.
- **Fix:** three indexes made by the installer. The longest search went from 783 to 4 ms; it
  needed the third, which holds 221 rows. The service gets ready once, before the first
  phone (`ftx_warm.py`): 1.6 s a phone. A caller that hangs up without a word ends
  before any of it: 0.3 s.
- **After, same Pi, same clock:** 20 phones, 0 of 361 late, the slowest ready in 7 s
  (55 of 309 late and 31 s with two indexes only). 40 phones: 5 of 437 late in one run,
  39 of 354 and 233 of 687 in others, so 40 is over what this Pi carries at 600 MHz.
- **Left:** installed on no node yet; a run at full clock on good power.

## BB-112: Messages pile up for phones that are gone

- **Seen:** 2026-12-27, pi-mule-1: 151,824 messages in the queues of 67 test phones that
  had left. The broker copied every later message into each, and keeps one for a day.
- **Causes:** (1) `ftx_channel.hang_up` used `SSLSocket.shutdown`, which drops the TLS
  layer. The reader then got encrypted bytes, crashed on them (`UnicodeDecodeError`, 23 in
  five days on the live service), and never took the phone's routes away. (2) A session had
  5 s to do so, too short while many leave a busy host. (3) Stopping the service with
  phones connected leaves theirs.
- **Fix:** (1) the socket under TLS is shut instead; (2) 60 s; (3) the service takes every
  phone's group routes away at its start, when nobody is connected. Direct messages still
  wait for a phone that is away.
- **A fourth cause, found later that day in the logs:** the Wi-Fi stopped under 23 phones. For
  9 of them the broker's thread was stuck sending to the phone that had left, and that thread
  is the one that takes the routes away. Each process waited its 60 s and ended without doing
  it; the broker logged 9 connections cut at that second. The link is now shut first, which
  frees the thread.
- **After:** no crash in 40 phones leaving together, and 20 phones left no routes. The fourth
  fix, and clearing at the start, have unit tests only.
- **Left:** 40 phones that lose the Wi-Fi together, with the fourth fix; clearing at the start,
  on a virtual node. B-50 limits such a
  queue to 2,000 messages.

## BB-117: A phone shows the old blurred map beside the new sharp one

- **What the person would see:** a straight edge on the map, blurred on one side and sharp
  on the other, after a map was replaced or got sharper.
- **Evidence:** iPhone with iTAK, 2026-12-29, two Pi 4B, of which only the standby had the
  sharper map. The phone loaded a hospital from the host, then moved to the standby's
  Wi-Fi. In the log it asked the standby for none of the tiles it had from the host.
- **Cause:** iTAK keeps tiles, and the address of a tile is the same in both maps. That
  version said nothing about how long to keep one. The next version said an hour, for
  enlarged tiles too.
- **Fix:** an enlarged tile may be kept for a minute, a stored one for an hour.
- **Closing iTAK does not help:** opened again on the standby's Wi-Fi, it still showed the
  old tiles and asked for none of them. They are kept on the phone.
- **Not covered:** tiles a phone kept before the change. Whether iTAK, ATAK, WinTAK, TAK
  Aware and TAKX follow the time they are given is not tested. If one does not, places a
  person has already looked at stay blurred there while the map gets sharper.
- **For the exercise:** load the map on every node before anyone joins. A map made for a new
  area has a new address, so no phone has old tiles for it.
- **Retest:** on an iPhone, with both nodes on the new version.

## BB-118: A direct message sent to someone away came twice

- **What the person would see:** at worst, the same private message twice after coming back.
  An app that knows the message's ID may show it once.
- **Evidence:** virtual node, 2026-12-29, `live_picture_run.py`, three runs of three.
- **Cause:** the broker hands over a waiting direct message as soon as the phone connects.
  `ftx_chats.py` (B-66) then found it noted as not confirmed yet, took it for one lost with
  an old connection, and sent it again.
- **Fix:** what was written to the phone since it came back is left out.
- **Retest:** `SIMULATED`, each message once, in two runs of two.

## BB-119: Ticked places did not count in the order of the sharper pictures

- **What the person would see:** only typed places and starting points got sharp first.
  Hospitals, fire stations and the other ticked kinds waited for their turn from the
  middle of the area out, up to half a day.
- **Evidence:** virtual node, 2026-12-29, a small area set up through the setup page: 191
  places installed, and "5 squares that matter most", all from the one typed place.
- **Cause:** the files are installed as `1-hospitals.kml`, by tier; `ftx_sharper.py` looked
  for `hospitals.kml`. The unit test made its file with the same wrong name.
- **Fix:** both use the installer's own name for a kind (`ftx_points.file_name`).
- **Retest:** `SIMULATED`, the same area on the virtual node, through the setup page: 62 squares
  that matter most, 2 of them done before the fix.

## BB-120: An iPhone could raise an emergency over LoRa but not end it

- **What the person would see:** iTAK shows the emergency as ended. Everyone else keeps it on
  their map for up to six hours, and may go looking for someone who is safe.
- **Evidence:** the Program Owner's iPhone, iTAK 2.12.3, 2026-12-30. Both nodes heard the
  cancel and refused it as a repeat.
- **Cause:** iTAK ends an alert with the type, `uid` and time of the raise, and only
  `cancel="true"` is new. `tak_alerts.py` took a message that was not newer for a repeat. ATAK
  gives its cancel a new time, so its test passed.
- **Fix:** a cancel with the time of its raise counts once.
- **Retest:** `test_what_itak_really_sends_crosses_and_ends`, which fails without the fix. With
  the fix running on both nodes for a trial, two cancels sent over LoRa arrived.

## BB-121: The LoRa gateway stopped for three minutes, twice in one day

- **What the person would see:** nothing crosses LoRa for about three minutes, emergencies
  included, and no page says so.
- **Evidence:** one node, 2026-12-30, at 11:06 with the installed program and at 13:47:51 with
  the newer one. Both times systemd's watchdog started it again after 180 s.
- **Cause:** not proven; two suspects, both read from the code that runs and both
  reproduced against stand-ins (`SIMULATED`). Every call to the radio was made on the
  gateway's main loop, and two places below it can hold a call without limit:
  - meshtastic 2.7.11, `MeshInterface._sendToRadio`, waits in `time.sleep(0.5)` for as
    long as the radio reports no free place. Firmware 2.7.26 reports a place again only
    once one is free (`MeshService::loop`), so a radio that cannot get on the air holds
    the caller. The heartbeat and the acknowledgements were sent with no check of the
    radio's room at all. Shown with the real library and a stand-in that answers as the
    firmware's source does (`test_lora_freeze.py`).
  - pyserial 3.5, `Serial.write`, retries for as long as the USB line takes nothing,
    because the library opens it with `write_timeout=0`. Shown with the real library on
    a serial line that nobody reads.
  - The handoff's third idea, a TAK client that does not read, cannot stop the main
    loop: that write waits with `await`, and the watchdog kept pinging through it.
  - Not the cause, though first suspected here: the library does not send old packets
    again with each new one. Its code keeps a packet only until the call that sent it
    ends, and a test written for that idea failed.
- **Fix:** the radio's calls run on a thread of their own, so the main loop never waits
  for the radio. Every packet, the heartbeat and acknowledgements included, waits its
  turn and for a free place. A call that has not returned after 35 s writes
  `radio stuck` to the log with the line it waits on, and the gateway starts again
  10 s later. The watchdog is 35 s, not 180 s, so a gateway that stands still starts
  again in about 45 s too; before the watchdog ends it, every
  thread's stack goes to the journal. The status page says when it last happened and
  why.
- **Retest:** `SIMULATED`. `test_the_gateway_never_waits_for_the_radio` fails without
  the fix. An hour in simulated time with a full radio, which for 50 s in every 10
  minutes gets nothing on the air: no stall, and each of 20 emergencies and 20 ends
  answered once. On a simulated meshtasticd 2.7.26 radio (`radio-full-twin.py`), 40
  packets at once held the library's caller 50 to 55 s in all and 6 to 7 s at once;
  through the radio's thread the gateway was held under a millisecond. Open: the
  overnight run on both nodes, and the next stop's log line.

## BB-122: A packet the gateway's radio refused was lost without a word

- **What the person would see:** an emergency, an answer or a chat sometimes does not
  go out on LoRa, and nothing says so.
- **Evidence:** found while building BB-121's test, from the firmware's source: a full
  queue drops a packet of the radio's own of lower priority to make room, but never one
  it relays for others (`MeshPacketQueue::replaceLowerPriorityPacket`). On a busy
  channel the queue fills with others' packets the gateway is never told of. The
  library then drops the refused packet (`if queueStatus.res: return`).
- **Fix:** the gateway reads the radio's refusals and puts each refused packet back in
  its own queue: an emergency, its answer, the heartbeat and acknowledgements up to 60
  times, anything else 3 times.
- **Retest:** `SIMULATED`, in the same simulated hour: with three tries for all, the
  answer to the first emergency was lost.
- **Cause:** open. The suspect and what speaks for it are in
  [the handoff](FINAL-SPRINT-HANDOFF.md#the-freeze-in-detail).
- **Fix:** open, part 1 of [the final sprint](FINAL-SPRINT.md).

## BB-130: After joining, the page gave only the server steps: no map and no layers

- **What the person would see:** the page after the join form ends once the TAK app is
  connected. The map step is folded away on the page before the form, and the layers are
  only on the node's own page. People left without the map or the places.
- **Evidence:** the iPhone session of 2026-12-30
  ([the handoff](FINAL-SPRINT-HANDOFF.md#what-the-iphone-session-of-2026-12-30-showed)).
- **Cause:** `ftx_person.steps` had one card for connecting and one for the check.
- **Fix:** one path of four steps, connect, the node's map, layers and check, for iTAK, ATAK
  and WinTAK (`ftx_person.path`). The node marks a step done when it sees it, from what
  nginx served the phone (`ftx_go.py`, `ftx-seen.log`); the person marks the rest, or skips
  a step on purpose (`phone-check.js`). Backlog B-85.
- **Retest:** `SIMULATED`. `test_the_page_after_joining_is_one_path_of_four_steps`,
  `test_the_map_and_layer_steps_are_seen_once_this_node_served_them` and
  `phone-check.test.mjs`, each failing without the fix. No phone has followed the path.

## BB-131: A phone already on TAK was sent to the map, with no way to join

- **What the person would see:** `go.<domain>` opens the browser map, which asks them to sign
  in. Someone whose app was connected as another person, or who wanted their own file, could
  not get to the join page.
- **Evidence:** the iPhone session of 2026-12-30.
- **Cause:** `ftx_go.py` answered a phone with a TAK connection in the last five minutes with a
  redirect to the map.
- **Fix:** such a phone gets one page with **Open the map** and, below it, **Join, or join as
  someone else** (`choice_page`).
- **Retest:** `SIMULATED`. `test_the_common_page_redirects`, which fails without the fix.

## BB-132: Going back to the join page after joining offered an empty form

- **What the person would see:** the form again, as if they had not joined. Joining again
  with the same callsign is refused as taken, and the steps they had are gone.
- **Evidence:** the iPhone session of 2026-12-30.
- **Cause:** the join page knew nothing of the browser that asked.
- **Fix:** the steps page sets a cookie, `ftxjoined`, with the account name and the link,
  for https only and out of reach of scripts. The join page then shows **You joined as**,
  the four steps and the checks, and the link while it lasts (`ftx_person.joined`). **Join
  as someone else** shows the form.
- **Retest:** `SIMULATED`. `test_a_browser_that_joined_is_shown_who_not_an_empty_form`,
  which fails without the fix.

## BB-133: A participant met OpenTAKServer's own sign-in page and could not join

- **What the person would see:** OpenTAKServer's sign-in, which asks for a password they
  were never told, with no way to our join page. Its dashboard and video lists show the
  same way to anyone who opens them.
- **Evidence:** the iPhone session of 2026-12-30.
- **Cause:** nginx served OpenTAKServer's web pages at every address but ours, and the
  pages' own sign-in check leads to their sign-in page.
- **Fix:** a browser that the setup page has not marked as the administrator's (`ftxots`)
  is sent from those pages to the join page, and from the video pages to the browser map's
  live video (`nginx-ots.conf`, and `patch-ots-map.mjs` for the pages' own links). The join
  page shows who the browser joined as, also while joining is off, and signs it in to the
  map. The administrator keeps them through **Open OpenTAKServer** on the setup page.
- **Retest:** `SIMULATED`. `test_ftx_nginx_pages.py` runs the rendered nginx configuration
  on loopback and asks for every page of OpenTAKServer-UI at the pinned commit as a
  participant and as the administrator; it fails without the fix.
  `patch-ots-map.test.mjs` runs the two patched sign-in checks. The browser map with the
  patch is not built yet.

## BB-134: The radio page told iPhones to turn Read-Only Mode and the converter on

- **What the person would see:** with Read-Only Mode on, iTAK sends nothing, says nothing
  and sends nothing later, the emergency button included. With Mesh to CoT Converter on,
  strangers' radios become contacts. With location set to Never, an old position goes
  out as if it were new.
- **Evidence:** the iPhone session of 2026-12-30: four strangers' radios became contacts
  in 4 minutes with the converter on.
- **Cause:** `away.html` and the guide's LoRa section gave advice read from the app's
  source, never tried on a phone (B-71).
- **Fix:** both say Read-Only Mode off, the converter off and location on, and that the
  app may turn Read-Only Mode on by itself. They also say that chat in iTAK has no photo
  button, so a photo goes on a pin, saved to Files first, and that drawings need
  **Broadcast**. The cards say the same.
- **Retest:** `SIMULATED` only as far as the words go:
  `test_the_check_and_the_radio_page_are_on_the_join_site` checks them, and fails on the old
  page. The settings themselves are validation part B.

## BB-135: An iPhone by USB gave no internet on one node, and nothing said why

- **What the person would see:** the setup page says the MULE has no internet. It does not
  say that this MULE lacks the helper for iPhones, or that the iPhone is waiting for Trust or
  for Personal Hotspot, or which of the two MULEs it is: they look the same.
- **Evidence:** the iPhone session of 2026-12-30. The node with `usbmuxd` worked; the other
  had none.
- **Cause:** `usbmuxd` came with installs after the first one, and the card had no way to see
  an iPhone that gave no network.
- **Fix:** each look (`ftx_wan.py`, `iphone_needs`) reads the USB devices for an Apple one,
  then whether `usbmuxd` is there, whether it has paired with that iPhone
  (`/var/lib/lockdown/<UDID>.plist`, as usbmuxd's source names it) and whether its link has
  an address. The card names the node and says which is missing. Running the standard
  install again adds `usbmuxd`; a test keeps it in the install and the offline kit.
- **Retest:** `SIMULATED`. `test_an_iphone_plugged_in_is_told_what_it_still_needs` and
  `test_the_card_names_the_node_and_what_the_iphone_needs`, failing without the fix. Not on
  a node with a real iPhone yet.

## BB-136: Two programs asked an iPhone on USB for an address

- **What the person would see:** nothing, or a connection that comes and goes.
- **Evidence:** the iPhone session of 2026-12-30: NetworkManager and systemd-networkd both
  asked.
- **Cause:** NetworkManager was kept off the node's own interfaces by name, and a phone's
  interface has none fixed.
- **Fix:** NetworkManager leaves every USB network alone by its driver, the drivers that
  `wan.network` gives to systemd-networkd (`ftx_render.unmanaged_devices`, with
  NetworkManager's own documentation quoted).
- **Retest:** `SIMULATED`. `test_only_networkd_asks_a_usb_phone_for_an_address`, failing
  without the fix. Whether NetworkManager on the node drops a device it already holds when
  told to reload is to be seen on a node.

## BB-137: A message to someone away gave no sign that it waits

- **What the person would see:** a direct message to someone who has left looks sent, and
  nothing says that it waits until they are back.
- **Evidence:** the iPhone session of 2026-12-30.
- **Cause:** OpenTAKServer keeps such a message in its queue for the person and says nothing.
- **Fix:** after routing a direct message, the CoT parser asks `ftx_presence.answer_away`,
  which sends the writer one answer from **MULE**, "BRAVO is away. They get your message
  when they return.", once for each absence. Not to a writer on LoRa or in the browser, and
  not about someone the writer's groups would hide (`patch-ots-position.py`, `AWAY_MARKER`).
- **Retest:** `SIMULATED`. `test_a_message_to_someone_away_is_answered_once` and
  `test_no_answer_where_it_would_be_wrong`, failing without the fix. Not run against
  OpenTAKServer's database or on a phone.

## BB-138: Opening a contact with no place moved the map to 0, 0

- **What the person would see:** the map jumps to the sea off Africa.
- **Evidence:** the iPhone session of 2026-12-30, in iTAK.
- **Cause:** a contact whose only place is 0, 0, from a phone that never knew where it was
  or from a chat without a place. Opening it is iTAK's own; the people shown when someone
  is away already leave out 0, 0 (`as_away`).
- **Fix, partly:** the browser map no longer draws anyone at 0, 0 (`knownFix`,
  `patch-ots-map.mjs`, in the next build). iTAK's own behaviour is not in reach, but
  what the node sends it is: the "is away" answer stands where the writer's message was
  written, and none goes for a message at no place (BB-184). A chat from the browser map
  by someone who shared no place, and a chat from LoRa, still stand at 0, 0 (B-110).
- **Retest:** `SIMULATED`, `patch-ots-map.test.mjs`. iTAK open, validation part B.

## BB-140: Old test clips stood in the TAK video list and looked live

- **What the person would see:** iTAK's list from the server held test clips beside
  **Live camera**. Someone could open an old clip and take it for what is happening now.
- **Evidence:** the Program Owner's iPhone, iTAK 2.12.3, 2026-12-30
  ([the handoff](FINAL-SPRINT-HANDOFF.md#what-the-iphone-session-of-2026-12-30-showed)).
- **Cause:** `patch-ots-video.py` added the live camera to OpenTAKServer's own list, which
  holds every video a test or a TAK app ever added to its database. Nothing there says
  whether one is live.
- **Fix:** both lists, `/Marti/vcm` and `/Marti/api/video`, hold the live camera and nothing
  else (Program Owner, 2026-12-30: "The TAK video list holds live cameras only"). A node
  patched before is changed on its next install.
- **Retest:** `test_tak_apps_list_live_cameras_only_never_old_clips`, which fails without the
  fix, runs both lists with a clip in a fake database, on the pinned source and on a source
  patched the old way. Not retested in ATAK, iTAK, WinTAK, TAK Aware or TAKX.

## BB-180: Three radio tests ran nowhere

- **What the person would see:** nothing. The tests of the emergency answer's priority, the
  LoRa load and remote users skip without the Meshtastic client, and the only job that has
  the client did not run them, so a break in them would not have been noticed.
- **Evidence:** GitHub's Python job on 7acc9d1e failed
  `test_the_answer_goes_behind_emergencies_and_ahead_of_chat` for want of the client.
- **Cause:** `test_tak_alerts.py` needed the client without asking for it, and
  `test_tak_alerts.py`, `test_lora_load.py` and `test_remote_users.py` were not in the LoRa
  job's list of radio tests, which fails on any skip (BB-100).
- **Fix:** the test skips without the client, the three files are in the LoRa job, and
  `tools/validate-docs.sh` check 28 fails any test file that skips without the client and is
  not in that job. The check was seen to fail with the two files missing.
- **Retest:** `SIMULATED`. All three files pass with the client (60 tests, none skipped).

## BB-181: The failover twin stopped at its first heartbeat

- **What the person would see:** nothing on a node. GitHub's LoRa job failed, so the check
  that the standby hears the host and takes over did not run.
- **Evidence:** the LoRa job on 7acc9d1e: `'Gateway' object has no attribute 'for_radio'`.
  Seen again here against two simulated radios before the fix.
- **Cause:** `failover-twin.py` and `dm-twin.py` made their gateways without `__init__`
  and set a few parts by hand. Part 1 sends every packet through the radio's queue, which
  `__init__` makes, so the twin's gateway had none. The node's own gateway always has it.
- **Fix:** both twins build their gateways as the node does. A unit test fails if any twin
  makes a gateway without `__init__`; it was seen to fail on both twins first.
- **Retest:** `SIMULATED`. The unit test passes. Here, the twin now sends the heartbeat to
  the radio; the two simulated radios on this machine did not hear each other, so the full
  twin is left to GitHub's LoRa job.

## BB-182: The pinned Pillow had no wheel the arm64 check accepts

- **What the person would see:** nothing on a node. GitHub's toolchain check for arm64
  failed, so a builder could not know the tools would install on an arm64 machine.
- **Evidence:** the check on 7acc9d1e: `No matching distribution found for pillow==13.0.0`.
  Seen again here with the same `pip download` before the fix.
- **Cause:** Pillow 13.0.0 publishes aarch64 wheels for glibc 2.28 only, and
  `tools/check-toolchain-arm64.sh` resolves the lock for `manylinux2014_aarch64`.
- **Fix:** `pillow==12.2.0` in `tools/requirements-dev.txt` and in both page jobs. It has
  wheels for Python 3.12 and 3.13 on x86_64 and aarch64 at manylinux2014.
  `test_dev_lock.py` keeps the jobs and the lock on one version.
- **Retest:** `SIMULATED`. The same `pip download` resolves; the tests that draw pictures
  passed with Pillow 12.2.0 (110 passed, 1 skipped for numpy, as before).

## BB-183: The browser check still signed a participant in on OpenTAKServer's page

- **What the person would see:** nothing on a node. GitHub's WAN-independent data flow job
  failed at stage `itak-anonymous` on every screen size, and then at "halow stopped
  recovery failed".
- **Evidence:** that job on 7acc9d1e; the coordinating session reports it green on 2de9a746,
  before part 2.
- **Cause:** `browser_ui_smoke.py` opened OpenTAKServer's sign-in as a participant. Part 2
  sends a browser without the administrator's mark from there to the join page (BB-133),
  as the Program Owner decided, and the join page's policy lets it fetch nothing, so the
  check's request failed. The check was wrong, not the node. "Recovery failed" was the same
  failure read again: the recovery check counted every earlier result, and both of its own
  checks had passed.
- **Fix:** the check follows the decided paths. Without the mark, OpenTAKServer's sign-in
  and the administrator's map lead to the join page and the participant's map; the
  anonymous iTAK check asks outside the page. With the mark, as the setup page's **Open
  OpenTAKServer** sets it (`ftx_setup.OTS_MARK`), it signs in, the participant's account
  lands on its map, and the dashboard's iTAK dialog is checked. Each bearer's recovery
  check reads its own results only.
- **Retest:** `SIMULATED`, in part. Two unit tests of the new parts of the check fail
  without them. The check itself needs the rebuilt browser map (`patchLogin`) and runs in
  GitHub's job; it was not run here, since Chromium is not on this machine.

## BB-184: The "is away" answer stood at 0, 0

- **What the person would see:** in iTAK, opening **MULE**, the sender of "BRAVO is away",
  moves the map to the sea off Africa (as BB-138).
- **Evidence:** part 2's report: the answer is a chat built without a place. Not seen on a
  phone yet.
- **Cause:** `group_chat_xml` puts every chat the server writes at 0, 0, and a TAK app makes
  its sender a contact at that point.
- **Fix:** the answer carries the point of the message it answers, the writer's own. A
  message at no place (0, 0, or off the globe) gets no answer; the person away is still
  shown as away. `ftx_presence.known_point`, `group_chat_xml(point=...)`.
- **Retest:** `SIMULATED`. `test_the_answer_stands_where_the_writer_is_never_at_0_0` fails
  without the fix. Not tried in ATAK, iTAK, WinTAK, TAK Aware or TAKX.

## BB-170: A gateway test failed, not skipped, without the Meshtastic client

- **Note:** the same fault as BB-180, found and fixed the same way on another branch of the
  sprint. The merged test carries one `importorskip`; both numbers stay, none is reused.

- **What the person would see:** `pytest` on a computer without `.venv-lora` reports one failure
  in `test_tak_alerts.py`, though the handoff says the gateway's tests are skipped there.
- **Evidence:** found 2027-01-01 by `validate.py sim` run with the plain environment:
  `test_the_answer_goes_behind_emergencies_and_ahead_of_chat` failed on
  `ModuleNotFoundError: No module named 'meshtastic'`, raised by the gateway's `encode()`.
- **Cause:** the test reaches `encode()`, which imports the Meshtastic client, and had no
  `pytest.importorskip("meshtastic")` as the other tests that reach it have.
- **Fix:** the test skips without the client.
- **Retest:** `SIMULATED`. Without the client it is skipped, and `validate.py sim` counts it as
  skipped; with `.venv-lora` it runs and passes.

## BB-171: An answer to an emergency could not be told from a chat in the gateway's log

- **What the person would see:** nothing. The validation test could not count the answers of
  B-80 from the journal: the gateway logged an answer as a chat from the node, like any other.
- **Evidence:** found 2027-01-01 while writing `validate.py watch V-17`.
- **Cause:** the `tak->lora` log line named kind, sender and recipient, not that it was an
  answer.
- **Fix:** the line carries `"answer": true` for an answer, and nothing new for anything else.
  The answer's words are still not logged.
- **Retest:** `SIMULATED`. `test_the_log_marks_an_answer_so_the_validation_can_count_it`, which
  fails without the fix. On a node: V-17.

## BB-185: Two builds of the browser map from one source made two archives

- **What the person would see:** nothing on a phone. The archive the local session builds to
  publish would not match the SHA-256 in `install.sh`, so the install would refuse it, and
  nobody could show that a published archive came from this source.
- **Evidence:** found 2027-01-01 while building `ftx-browser-map-3`: two builds of one tree gave
  `9bb2992e...` and `107f4053...`. The only difference was one line, `versionDate`, in the
  chunk that carries `src/_versions.ts`, and the chunk names that hash it.
- **Cause:** OpenTAKServer-UI's `build` script runs `ts-appversion`, whose source writes
  `versionDate: '${new Date().toISOString()}'`, the time of the build. The handoff's "the
  same source always makes the same archive" held only for the archive step.
- **Fix:** `tools/build-ftx-ui.sh` runs the script's three steps itself and sets
  `versionDate` to the pinned commit's own date, in UTC.
- **Retest:** `SIMULATED` on the cloud machine. Two builds from fresh folders both gave
  `84c64efba8445d0389f97748e2a22f229866fe73c223b9f940afcbc0a22ea532`, the value pinned then in
  `install.sh`. After the TAK-style map, two more builds both gave the value pinned now.
  `test_the_browser_map_build_writes_no_time_of_its_own` fails without the fix.
  The local session builds it a third time before it publishes.

## BB-186: A teardown test read the real voice folder and failed when not root

- **What the person would see:** nothing; GitHub's Python job failed on `1a0f7d5e`.
- **Cause:** `test_plan_on_a_node_never_set_up` gave `ftx_teardown.plan` seven folders, and
  part 5 added an eighth, the voice folder, whose default is `/var/lib/private/ftx-voice`.
  A user who is not root may not look there.
- **Fix:** the test names all eight. It fails without the change when run as a user who is
  not root, as GitHub's runner is.

## BB-187: The compiled browser check asked its anonymous question with a client that does not trust the node

- **What the person would see:** nothing; GitHub's WAN-independent data flow job failed at
  stage `itak-anonymous` on `1a0f7d5e`, after BB-183.
- **Cause:** BB-183 moved the anonymous request for the iTAK settings to Playwright's own
  request client, because the join page lets nothing be fetched. That client does not use the
  browser's trust of the node's certificate, and threw.
- **Fix:** the check sets the setup page's mark first, opens OpenTAKServer's own sign-in, not
  signed in, and asks from that page, as it did before part 2. The mark only chooses the page.
  `test_anonymous_itak_settings_are_asked_on_opentakservers_own_sign_in` fails without it.
- **Retest:** GitHub's job on the next push.

## BB-188: A white team would be drawn black on the TAK-style browser map

- **What the person would see:** found 2027-01-01 while building B-113, before anyone saw
  it. OpenTAKServer 1.8.4 gives the team White the colour `#000000` (`models/Team.py`), so
  a circle filled with the server's colour would be black where ATAK draws white.
- **Fix:** the TAK-style map takes a team's colour from its name, as ATAK's 14 team colours
  are named (`takColour` in `patch-ots-map.mjs`), and uses the server's colour only for a
  name it does not know. The arrows of the map with the switch off are as before.
  `people are circles in their team colour with ATAK's role letter` fails without it.
- **Retest:** V-77, with one phone on the team White.

## BB-189: Two checks of the TAK-style map broke on GitHub

- **What the person would see:** nothing; GitHub's page job and offline history job failed on
  `85d527e0`.
- **Cause:** the page check loads its test page six times into one browser window with
  `set_content`, which keeps the window. Its script declared its names with `const` at the top
  level, so the second load threw "already been declared" and stopped, and the check counted
  the switches' empty box as a TAK-style part on the map with the switch off. Node, where the
  script was tried, ran it once. (It also named one `top`, which a browser reserves.)
  Separately, `history_smoke.py` compared the browser access reply exactly, and the reply now
  always says `tak_map`.
- **Fix:** the script runs inside a function, and `top` is `topLeft`; the smoke expects
  `"tak_map": false`, the switch's default. Only test files changed.
- **Retest:** GitHub's jobs on the next push.

## BB-190: An update gave the new browser map to the host only

- **What the person would see:** after a takeover, the older browser map: no voice, no
  TAK-style map and the old menus, with nothing saying why.
- **Evidence:** two virtual nodes updated from `aea2b1538` to `f041f7980` with
  `--browser-ui`, 2027-01-01. The host had `ftx-browser-map-3`, the standby still had
  `ftx-browser-map-2`.
- **Cause:** `install.sh --configure` installs the map in the host's part of the script. A
  standby skips that part, and the archive it was given, without a word. The takeover runs
  with no internet and keeps the pages it finds.
- **Fix:** a standby installs the archive it is given.
- **Retest:** `test_a_standby_takes_the_map_it_is_given`, which fails without the fix.

## BB-191: The validation test could not tell which version a node runs

- **What the person would see:** `version: NOT RUN, no git` on every node, so a report would
  not say what was tested. The guide also sent people to a folder without the program.
- **Evidence:** `validate.py mule --local` on a virtual node, 2027-01-01.
- **Cause:** the program asked git. `install.sh` copies the version to `/opt/fml-ftx/repo`
  without its `.git` and without `test/ftx-2027-iec`, and writes the commit to `COMMIT`. The
  test's fake node answered git, which no real node does.
- **Fix:** the program reads `COMMIT`, and a missing one is a FAIL. The guide names
  `/opt/fml-ftx/src`.
- **Retest:** `test_a_healthy_node_passes_and_every_command_only_reads`, which fails without the
  fix. `SIMULATED`, on the same virtual node.

## BB-192: A switch on the setup page still showed its old state after it was pressed

- **What the person would see:** "The TAK-style map is on" above a card that said "TAK-style
  map: off", with a button to turn it on. They would press it again.
- **Evidence:** a browser on a virtual node, 2027-01-01.
- **Cause:** the page was made at once, and root writes the switch a moment later. Live video,
  recordings and voice work the same way.
- **Fix:** the page waits for the new state, at most 4 seconds (`Wizard.wait_switch`).
- **Retest:** `test_a_switch_shows_its_new_state_on_the_next_page`, which fails without the fix.
  `SIMULATED`.

## BB-193: The onboarding test called two correct refusals faults

- **What the person would see:** nothing wrong. The join page says "That exercise code is not
  right" as it should. `onboarding_run.py` said FAIL for a wrong code and a callsign in use.
- **Evidence:** the run against a virtual node, 2027-01-01: 34 passed, 3 failed. The third was
  the tester's own address, which was already on TAK.
- **Cause:** the message got `role=alert` for screen readers, and the run looked for the exact
  old tag.
- **Fix:** the run accepts attributes on the message.
- **Retest:** `test_it_reads_why_the_join_form_said_no`, which uses the page's own code and
  fails without the fix. `SIMULATED`.

## BB-194: A LoRa radio left at low power counted as set up

- **What the person would see:** LoRa that reaches only a short way, with nothing saying why.
- **Evidence:** both real radios (RAK4631) were set to -3 dBm for a bench test, 2027-01-01. The
  setup does not look at the power, so it would call them "already set up".
- **Cause:** `ftx_radio.py` neither sets nor compares the transmit power.
- **Fix:** in the US, less than 22 dBm is a wrong setting. Setting a radio up asks for 0, the
  firmware's word for the region's limit. Other regions are not compared, as some allow less.
- **Retest:** `test_a_radio_turned_down_is_named_and_set_to_full_power_again`, which fails
  without the fix. `SIMULATED`. On the next start of the two nodes with this version, each
  radio is set again and reads back 0 or 30.

## BB-195: On a fresh card the setup page never opened

- **What the person would see:** the setup Wi-Fi appears, the phone joins it, and
  `https://mule.local/setup/` does not open, however long they wait.
- **Evidence:** a virtual node, from an untouched Debian 13 image with the one-line install,
  2027-01-02. After 7 minutes OpenTAKServer had not answered, `ftx-ots-bootstrap` had given up,
  and nginx, which needs it, never started.
- **Cause:** at its first start OpenTAKServer downloads 10 MB of marker pictures from GitHub,
  with no time limit, before it listens. That download stood still at 2.5 MB, while the same
  file took 1.7 s by curl on the same node. With no internet it fails at once, so nodes set up
  offline never showed it.
  The network it ran on slows many connections to GitHub to a crawl, as a weak hotspot can.
- **Fix:** `install.sh` fetches the file, pinned, and goes on without it. OpenTAKServer only
  reads that copy. The offline kit holds it too. Every file `install.sh` downloads now
  goes on from where it stood, on a new connection, when one stays below 30 kB/s for 10 s.
- **Retest:** `test_the_server_starts_without_downloading_anything` and
  `ftx_install_icons.bats`, which fail without the fix, and the same fresh install again.

## BB-196: The one-line install stopped while a fresh Debian updated itself

- **What the person would see:** "Could not get lock /var/lib/apt/lists/lock. It is held by
  process 829 (apt-get)", and nothing installed. The same line worked two minutes later.
- **Evidence:** two virtual nodes from an untouched Debian 13 image, 2027-01-02.
- **Cause:** Debian updates its own packages just after its first start, and apt-get stops at
  once when another one is running.
- **Fix:** `bootstrap.sh` and `install.sh` say that they wait, for up to 10 minutes.
- **Retest:** `ftx_install_apt.bats`, which fails without the fix.

## BB-197: Places came without one of their lists

- **What the person would see:** under Places, "a usual list did not answer (Overture Maps: HTTP
  Error 410: Gone)", and fewer clinics, pharmacies and fire stations on the map.
- **Evidence:** a virtual node's first map download, 2027-01-02.
- **Cause:** Overture Maps moved its map tiles; `tiles.overturemaps.org` answers 410.
- **Fix:** the address where they are now, in Overture's own storage.
- **Retest:** the new address answers for the release in force. All the Places' newest file was
  not a PMTiles file that day; the other lists stood in, and the page says so.

## BB-198: Operations knew no other MULE when a cable joins them

- **What the person would see:** "No other mule is known here yet" under **Links between
  mules**, with mule-2 connected and named above it. And "1 not heard for over a day" on a
  server an hour old, for someone who had only opened the browser map.
- **Evidence:** two virtual nodes set up from blank cards, 2027-01-02 (SIMULATED).
- **Cause:** only radios were counted as links; and never heard was counted as a day.
- **Fix:** a cable is a link of its own when neither node has a radio for the mesh.
  "Joined, never heard" has its own line. Someone whose account was deleted leaves the list
  once silent, where they would have been called quiet.
- **Retest:** tests fail without each fix; then the same two virtual nodes.

## BB-199: A power cut or Stop threw a map download away

- **What the person would see:** hours into a map download the power goes. After the start the
  setup page says "No maps on this MULE yet" and nothing of the download. Starting it again
  deletes what had come. "Stop (finished tiles are kept)" had no way to go on either.
- **Evidence:** a virtual node set up from a blank card, 0.2 GB into its first map (SIMULATED).
- **Cause:** the plan was kept in memory only, and a new plan has a new name.
- **Fix:** the plan is kept in a file until its maps are handed over (`ftx_unfinished.py`).
  The MULE goes on by itself after a start and when internet comes back; after Stop, with
  **Go on with the map pull**. The same area again keeps what came; another area says what
  it deletes.
- **Retest:** `test_ftx_unfinished.py`; then a power cut on the virtual node.

## BB-200: After a start, a MULE's Wi-Fi may answer no names

- **What the person would see:** a phone joins the second MULE's Wi-Fi and gets an address, but
  `mule.local`, the join page and every other name fail until that MULE starts again. Its
  status page says "Addresses and names for phones: OK".
- **Evidence:** `onboarding_run.py` on two virtual nodes, 5 of 41 steps (SIMULATED). dnsmasq
  listened on 127.0.0.1 only: it started 3 s before br0 got 10.77.0.2. Both real nodes
  listened on their own address when looked at the same day.
- **Cause:** `bind-interfaces` takes the addresses there are at the start. The check looked
  only whether the program runs.
- **Fix:** `bind-dynamic`, and the check asks on the node's own address.
- **Retest:** the two tests. On the virtual node, no names after 2 of 2 starts without the fix,
  names after 3 of 3 with it (SIMULATED).
