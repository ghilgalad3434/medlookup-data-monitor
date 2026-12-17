# What this tool borrows from the Rankd Suite

Decision 0013 in the suite: a tool in its own repository imports suite code only through its `suite_bridge.py`, and lists what it borrows in two places that must agree: this file, and the suite's `docs/external-repos.md`. Check both before changing the bridge.

Bridge: `suite_bridge.py`. The suite is found through `RANKD_DIR`, else `..\rankd-suite`.

| Borrowed | Notes |
|---|---|
| `rankd_auth.LOGS_DIR` | Log: `logs\medlookup-monitor.log` |
| `core.profiles.load_profile()` | Profile `own` (LatAmMeds is an own site). Reads config, never saves it |
| `core.profiles.state_dir(cfg, "medlookup-monitor")` | Writes only under `state\own\medlookup-monitor\`: `fda.json`, `us_top.json`, `last_run.json`, `preview.html`, the last 6 report CSVs |
| `core.storage.load_json()` / `save_json()` | |
| `core.notify.notify(..., html=True, attachments=[csv], to=..., immediate=True)` | The report email, sent right away, never queued for the digest. Internal only |
| `core.issues.report()` / `sweep()` | Source `medlookup-monitor`; keys `medlookup:login:<host>`, `medlookup:site:<host>`, `medlookup:blocked:<host>`, `medlookup:blocked:api.fda.gov`, `medlookup:cms` |
| `core.web.headers()`, `is_blocked()`, `retry_after_seconds()`, `blocked_title()`, `blocked_details()` | Tool name `MedlookupDataMonitor`. Requests go to the site, `api.fda.gov` and `data.cms.gov` |
| `own_sites.json` → `clients[].wp_credentials[]` (read-only) | LatAmMeds' username and application password (`vault:wp:latammeds.link`) |
| `rankd_config.json` → `medlookup_monitor` (read-only, optional) | Settings; see README |
| `core.run` | Task Scheduler runs `monitor.py` through it (`Install-Task.ps1`) |

`tests/test_suite_bridge.py` checks the borrowed functions' arguments against the real suite when it's on the machine.

## Block for the suite's docs/external-repos.md

```markdown
## medlookup-data-monitor (`Documents\GitHub\medlookup-data-monitor`)
Bridge: `suite_bridge.py`. Its own list: `docs/suite-contract.md` there. Own profile only (LatAmMeds).

| Borrowed | Notes |
|---|---|
| `rankd_auth.LOGS_DIR` | `logs\medlookup-monitor.log` |
| `core.profiles.load_profile()`, `state_dir()` | Profile `own`; writes only under `state\own\medlookup-monitor\`; never calls `save_config()` |
| `core.storage.load_json()` / `save_json()` | |
| `core.notify.notify()` with `html`, `attachments`, `to`, `immediate=True` | Its biweekly report email (not the digest) |
| `core.issues.report()` / `sweep()` | Source `medlookup-monitor` |
| `core.web.headers()`, `is_blocked()`, `retry_after_seconds()`, `blocked_title()`, `blocked_details()` | Tool name `MedlookupDataMonitor` |
| `own_sites.json` `clients[].wp_credentials[]` (read-only) | `vault:wp:latammeds.link` |
| `rankd_config.json` `medlookup_monitor` (read-only) | Optional settings |
| `core.run` | Scheduled task `\Rankd\MedLookup monitor`, every 2 weeks |
```
