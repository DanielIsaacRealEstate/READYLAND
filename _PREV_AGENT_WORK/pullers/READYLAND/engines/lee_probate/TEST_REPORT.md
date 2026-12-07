# lee_probate - TEST REPORT (2026-12-06, 20:25 WAT)

## RESULT: NOT PASSING - live pulls blocked by Akamai at sign-in

| Test | Result |
|---|---|
| Portal reachable from this PC (Scrapling HTTP) | PASS (HTTP 200, not geo-blocked) |
| Login file present (creds\_paths.json -> mx_creds.json) | PASS |
| Sheet login = mx_creds.json login | PASS (user yes, password yes) - so this is not a password problem |
| Sign-in, headed Chrome (test 4, 20:12) | FAIL - Akamai bot-check page after submit; engine waits 10 min for a manual click |
| Range / name / number searches, docs, folders | NOT RUN (blocked at sign-in) |
| Legacy Lee index (backfill-lee --no-ocr) | RUNNING - 107/125 at 20:23, master rows so far: 100 Lee |
| Launcher preflight, menu parse, engines list | PASS (0 parse errors; `core.launch engines` exit 0) |
| SETUP shows portal logins yes/no | PASS (26 portals yes, floridapublicnotices no) |
| T1-T16 edge cases through the .bat | NOT RUN (scripted-input harness unfinished) |

Last successful Lee sign-in: legacy puller, 2026-12-04 15:00. Probably an Akamai cooldown after today's repeated probes.
Next step: wait several hours, then run the menu with the window visible. If the bot-check shows up, click through the sign-in yourself in that window; the run carries on by itself.
