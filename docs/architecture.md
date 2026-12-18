# How it works

## One run (`monitor.py` → `medlookup_monitor/runner.py`)

1. **Config and login** (`suite_bridge.load_profile("own")`): settings from `medlookup_monitor`, LatAmMeds' WordPress login from the own profile's `wp_credentials`. No login → a `high` issue and exit code 1.
2. **Site report** (`site.py`): `GET /wp-json/medlookup/v1/report` with the application password. It holds every drug's names, statuses and brands, the plugin's data-check results and the open missed searches. Failure → an issue saying what to fix (login, permission, plugin version, block, unreachable) and exit code 1; nothing is sent.
3. **Official lists** (`reference.py`): the CSVs in `data/reference/`, imported from the WHO, CNIS and IGSS files by `import_lists.py` (`lists_import.py`).
4. **US most prescribed** (`cms.py`): Medicare Part D Spending by Drug from data.cms.gov, ranked by claims in its latest year, top `us_top`. Saved in `state\own\medlookup-monitor\us_top.json` and downloaded again after 30 days. If the download fails, the saved copy is used and the email says so.
5. **FDA comparison** (`fda.py`): up to `fda_per_run` drugs, never-checked and renamed ones first, then the oldest results (older than `fda_recheck_days`). Results are saved in `fda.json`, so every run's email shows all known differences. A block stops the FDA part for that run (an issue), and the rest of the report still goes.
6. **Gaps** (`gaps.py`): every list entry and every top-US medicine is reduced to name keys (`names.py`), merged across lists, and compared with MedLookup's keys. Missed searches are matched against both.
7. **Email** (`report_email.py`): HTML plus one CSV with everything, sent through the suite's `notify(..., immediate=True)` to `report_to`. `last_run.json` keeps the counts for "Last report" next time. Open issues from earlier runs that didn't come back are swept as fixed.

## Matching names (`names.py`)
A name becomes one or more keys: accents and case removed, salt words dropped (sodium, clorhidrato, trometamol...), spelling differences evened out (ph→f, th→t, y→i, double letters, soft c→s, final vowel), combinations split on `+ / , y con and with` (and Spanish `e` before i/hi) and sorted, `X o Y` as either medicine, words in parentheses as another spelling. `SYNONYMS` maps US names to international ones. MedLookup's own names use `whole_aliases=False`, so "hydrocodone/paracetamol (acetaminofén)" on the site never counts as plain paracetamol.

## Decisions
- **Own repository, own email** (Dec 2026): separate from rankd-suite, borrowing its mail, config, vault and issues through `suite_bridge.py` (suite decision 0013). The report is its own email, not part of the morning digest; problems running the job are issues, which do go to the digest.
- **Every two weeks**, Monday morning, through the suite's job runner.
- **Lists:** WHO EML, Mexico's CNIS, Guatemala's IGSS Listado Básico (Guatemala has no national essential medicines list), and Medicare Part D top 1,000 by claims for "most prescribed in the US", going beyond the usual top-200 lists. The CDC's NAMCS drug tables were considered and not used: last available year 2015 and not ranked by use.
- **FDA:** the openFDA NDC directory, without an API key; at most 300 drugs (900 requests) a run to stay under 1,000 requests a day.
- **Logging failed searches** on the site: approved (MedLookup 1.5.0 logs the words only, rate-limited).
- **Read-only:** the monitor suggests; a person edits the site.

## Roadmap
- More countries' lists (one importer each), when wanted.
- An openFDA API key in the vault (`openfda.api_key`) would allow comparing every drug each run.
