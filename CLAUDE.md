# MedLookup data monitor

Checks the drug data of the MedLookup plugin on LatAmMeds every two weeks and emails a report: the plugin's own data check, US status compared with the FDA, searches that found nothing, and medicines on official lists (WHO, Mexico's CNIS, Guatemala's IGSS, US Medicare Part D top) that MedLookup doesn't have yet. It only reads; it never changes the site.

The work is directed here, but most of the code is written by Claude. Explain changes in plain language, keep changes focused, and **ask when unsure instead of guessing**.

## Read first
- `README.md`: what it does, setup, every option, how to import a new edition of a list.
- `docs/architecture.md`: how the pieces fit, and the decisions already made (don't reverse one without asking).
- `docs/suite-contract.md`: everything borrowed from the Rankd Suite. It must match the suite's `docs/external-repos.md`.

## Where it runs
- On the Windows 11 PC that runs the Rankd Suite, in `Documents\GitHub\medlookup-data-monitor` next to `rankd-suite`. Scheduled in Task Scheduler's `\Rankd\` folder through the suite's job runner (`Install-Task.ps1`).
- It belongs to the suite's **own** profile (`[CHGT]`, `state\own\`): LatAmMeds is an own site, never a client one.
- The suite's rules apply here too (decision 0013): no plain-text secrets, honest User-Agent (`docs/rules/web-requests.md` in the suite), profiles never mix, `notify()` only for internal mail.

## Commands (from this folder)
Python is called by full path on the PC: `C:\Users\bill\AppData\Local\Python\pythoncore-3.14-64\python.exe` (written `python` below).
- Report without sending: `python monitor.py --dry-run`
- Tests: `python -m unittest discover -s tests -t .`
- Lint: `python -m ruff check .` (settings in `pyproject.toml`)
- Secrets and User-Agent scan before committing (the suite's scanner, run from this folder): `set PYTHONPATH=..\rankd-suite` then `python -m core.secretscan --all`
- Import a list: `python import_lists.py <who|cnis|igss> <file> --edition "..." --published YYYY-MM-DD`

## Rules
1. **Only `suite_bridge.py` imports suite code.** Everything else takes what it needs as arguments, so the tests run without the suite. When the bridge borrows something new, update `docs/suite-contract.md` and the suite's `docs/external-repos.md` in matching changes.
2. **No secrets anywhere.** The WordPress application password comes from the suite config (`vault:wp:latammeds.link`), travels only in the Authorization header and is never logged. Tests use made-up values.
3. **Requests follow the suite's web rule:** headers from `core.web`, 2 s between requests to one host, one retry after a 429, a block reported as a block. The client is `medlookup_monitor/http_client.py`.
4. **Everything from the site or the lists is escaped** in the email (`html.escape`), and CSV cells that could be read as formulas are prefixed with `'`. Search terms are visitor input.
5. **Wording lives in one place:** `medlookup_monitor/report_email.py`.
6. **Keep it read-only.** It never writes to the site.

## Code quality: Claude is responsible
Treat each change as production code you own: PEP 8 and type hints on new functions; clear names, small focused functions, no dead code, comments that explain *why*. Secure by default: TLS verification on, no `shell=True`, no `eval`/`pickle`, validate what comes back from the network. Functional: run the tests and ruff, add tests for logic you change, handle errors instead of failing silently (log a warning or report an issue; no bare `except: pass`). Honest about limits: say exactly what couldn't be tested here (a real run on the PC, the live site, the FDA or CMS APIs) and how to check it. Flag problems you notice outside the task; don't fix them on the side.

## How to work
- Work on a branch; commit, push and open a pull request only for work that was asked for. Merging is done by hand.
- US English spelling everywhere.
- Instruction files never name the person directing the work.
- Responses about code are laid out in the suite's sections: **Steps taken**, **Choices made**, **Decisions for you** (numbered), **Next steps**, **On your PC**, **Not tested here**. Pull requests end with **What changed and why**, **On your PC** and **Not tested here**.
