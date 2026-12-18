# MedLookup data monitor

Every two weeks this tool checks the drug data on LatAmMeds (the MedLookup plugin) and emails one report:

- **On the site:** the plugin's own Data check (wrong badge wording, missing fields, duplicate names or brands, drugs not reviewed in a year).
- **US status compared with the FDA:** each drug's US status and controlled schedule against the FDA's current US listings (openFDA NDC directory).
- **Searches that found nothing:** what visitors typed that MedLookup didn't have, with a hint for each: a spelling of a drug that's already there, a medicine on the official lists, or probably a brand.
- **Medicines to consider adding:** medicines on the official lists that MedLookup doesn't have yet, everyday medicines first.
- **Coverage:** how much of each list MedLookup has, and whether a list has a newer edition due.

The full list of gaps and differences comes as a CSV attachment. The tool only reads: it never changes anything on the site.

The report has its own email, sent right away; it is not part of the morning digest. Problems with the job itself (login rejected, site or FDA blocked) go to the digest as issues, like every suite tool.

## The lists it compares against

| List | Country | Edition in this repo | Usual update |
|---|---|---|---|
| WHO Model List of Essential Medicines | Global | 24th list (2025) | every 2 years |
| Compendio Nacional de Insumos para la Salud (CNIS) | Mexico | CNIS 2025, DOF April 26, 2025 | full edition every 2 years, updates in between |
| IGSS Listado Básico de Medicamentos | Guatemala | March 2026 | about yearly |
| Medicare Part D Spending by Drug, top 1,000 by claims | US | downloaded automatically, refreshed monthly | yearly |

Guatemala has no national essential medicines list, so the IGSS list (the social security institute's) is used instead. The Part D list counts Medicare prescriptions, so it leans toward medicines for adults 65 and older.

The IGSS file is named "Julio 2026" but every page says "Marzo 2026"; the edition is recorded as March 2026.

Each list is imported once into `data/reference/` (see "New edition of a list" below). A medicine counts as **everyday** when it comes in a form taken at home (tablets, syrups, creams, inhalers, drops). Medicines given only by injection, IV solutions and vaccines are listed after the everyday ones.

### How names are matched
Lists use English or Spanish names, salts and different spellings. Each name is reduced to a key that comes out the same in both languages (amoxicillin = amoxicilina, acetylsalicylic acid = ácido acetilsalicílico = aspirin). A short table covers US names that differ from the international ones (acetaminophen = paracetamol, albuterol = salbutamol). A few names still won't line up; they show up as possible gaps, which is the safe side. To fix one, add the pair to `SYNONYMS` in `medlookup_monitor/names.py`.

## Setup (once, on the PC)

This repository sits next to the suite: `Documents\GitHub\medlookup-data-monitor` beside `Documents\GitHub\rankd-suite`. It uses the suite's config, Key Vault, email and issues through `suite_bridge.py` (see `docs/suite-contract.md`).

1. **MedLookup 1.5.0 or later** on LatAmMeds (it adds the report address this tool reads).
2. **LatAmMeds' WordPress login in the own profile.** Open `config\own_sites.json` in the suite and find LatAmMeds' entry in `clients`.
   - **If it already has a `wp_credentials` item for `https://latammeds.link`** (the shared `wpnotifications` login), there's nothing to add. That user only needs to be an **administrator** on LatAmMeds.
   - **If it has none:** in WordPress, create an application password for an administrator (Users → Profile → Application Passwords, name it "medlookup-data-monitor"). Save it in the Key Vault first: a new entry of type **Suite key**, Suite reference `wp:latammeds.link`, the password in its locked field. Then add this to LatAmMeds' entry, so the file holds only the reference:
     ```json
     "wp_credentials": [
       {"url": "https://latammeds.link", "username": "wpnotifications@coolhuntersgt.net",
        "app_password": "vault:wp:latammeds.link"}
     ]
     ```
   - Check, from the suite folder: `python -m core.config_keys check` says every key resolves. Note that the suite's own-site checks that read `wp_credentials` (vulnerabilities, administrators) then include LatAmMeds too.
3. **Optional settings** in `rankd_config.json` (all have defaults):
   ```json
   "medlookup_monitor": {
     "site": "https://latammeds.link",
     "report_to": "bill@coolhuntersgt.net",
     "us_top": 1000,
     "fda_per_run": 300,
     "fda_recheck_days": 90
   }
   ```
   `report_to` defaults to the own profile's notification address. `fda_per_run` is how many drugs are compared with the FDA each run (3 requests each; openFDA allows 1,000 requests a day without a key). The rest are compared in the next runs, and each result is kept for `fda_recheck_days`.
4. **Try it without sending:** from this folder, `C:\Users\bill\AppData\Local\Python\pythoncore-3.14-64\python.exe monitor.py --dry-run`. The report is saved as `state\own\medlookup-monitor\preview.html` in the suite folder. Open it in a browser.
5. **Schedule it** (every other Monday at 10:00, through the suite's job runner):
   ```
   powershell -ExecutionPolicy Bypass -File .\Install-Task.ps1
   ```
   That shows what it would create. Run it again with `-Apply` to create it. The `-ExecutionPolicy Bypass` is needed because the script isn't signed, and applies to that one run only.

## Running by hand

| Command | What it does |
|---|---|
| `python monitor.py` | A full run: checks and emails the report |
| `python monitor.py --dry-run` | Builds the report and saves `preview.html`; sends nothing |
| `python monitor.py --skip-fda` | Doesn't contact the FDA; earlier results are still shown |
| `python monitor.py --fda-limit 50` | Compares at most 50 drugs with the FDA this run |
| `python monitor.py --skip-us-top` | Leaves out the US most-prescribed list |

On the PC, write `python` as the full path above. The log is `logs\medlookup-monitor.log` in the suite folder.

## New edition of a list

When the report says a list is older than its usual cycle, download the new edition and import it:

```
python import_lists.py who  eml_export.xlsx   --edition "25th WHO EML (2027)" --published 2027-09-01
python import_lists.py cnis SALUD_xxxxxx.pdf  --edition "CNIS 2027"           --published 2027-04-30
python import_lists.py igss Listado-Basico.pdf --edition "Marzo 2027"         --published 2027-03-01
```

- **WHO:** list.essentialmeds.org → the full list → Export to Excel.
- **Mexico:** the DOF issue with the "Compendio Nacional de Insumos para la Salud versión ..." (Consejo de Salubridad General).
- **Guatemala:** igssgt.org → Listado Básico de Medicamentos (PDF).

Check the summary it prints (a big drop in the count means the file's layout changed), run the tests, and commit `data/reference/`. Importing a PDF needs `pypdf`, and the WHO file needs `openpyxl` (both already on the PC for the suite).

Adding another country later is one more importer in `medlookup_monitor/lists_import.py` and one more entry in `LISTS` in `medlookup_monitor/reference.py`.

## Tests

```
python -m unittest discover -s tests -t .
python -m ruff check .
```

The tests use small samples and fake web answers, so they need no internet. `tests/test_suite_bridge.py` also checks the bridge against the real suite when it's next to this folder (otherwise those 4 tests are skipped).

## Sources and licenses
- WHO Model List of Essential Medicines, World Health Organization (eEML, list.essentialmeds.org). Only medicine names, sections and routes are kept.
- Compendio Nacional de Insumos para la Salud 2025, Consejo de Salubridad General, Diario Oficial de la Federación, April 26, 2025.
- IGSS Listado Básico de Medicamentos, Instituto Guatemalteco de Seguridad Social.
- Medicare Part D Spending by Drug, Centers for Medicare & Medicaid Services (data.cms.gov), public domain.
- openFDA NDC directory, U.S. Food and Drug Administration (open.fda.gov). openFDA data is not validated for clinical use; the report only flags differences for a person to review.
