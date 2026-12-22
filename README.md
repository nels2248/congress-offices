# Congressional district offices map

A public map of every district office for current members of the U.S. House and Senate, plus
119th Congress district boundaries shaded by the current representative's party. Rebuilt every
night by GitHub Actions and hosted free on GitHub Pages. House offices are dots; Senate offices
are diamonds (senators represent whole states, so they have no district).

Data: [unitedstates/congress-legislators](https://github.com/unitedstates/congress-legislators)
(`legislators-district-offices.yaml` joined to `legislators-current.yaml` on bioguide id).

```
build.py                      downloads the data, writes site/offices.geojson, site/districts.geojson, site/meta.json
data/cd119.geojson            district shapes, downloaded once from the Census Bureau and simplified (cached)
site/index.html               the page (Leaflet map, filters, office list)
site/offices.geojson          the data, committed nightly when it changes
.github/workflows/nightly.yml runs build.py every night and publishes site/ to GitHub Pages
azure/                        same thing on Azure Functions + Azure SQL, for clients who need SQL
```

## Run it locally

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1            # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
python build.py
python -m http.server 8000 -d site    # open http://localhost:8000
```

Open it through the local server, not by double-clicking `index.html`: browsers block
`fetch()` of the data file from a `file://` page.

## Put it on GitHub (one time)

1. Create a **public** repo on GitHub (Pages is free for public repos), e.g. `congress-offices`.
2. Push this folder:
   ```powershell
   git init -b main
   git add .
   git commit -m "District offices map"
   git remote add origin https://github.com/<you>/congress-offices.git
   git push -u origin main
   ```
3. In the repo: **Settings → Pages → Build and deployment → Source: GitHub Actions**.
4. **Actions** tab → **Nightly build** → **Run workflow**. Takes about a minute.
5. Your site is at `https://<you>.github.io/congress-offices/` (also shown on the run's deploy step).

After that it runs every night at 08:17 UTC with nothing to maintain.

## How the nightly run works

1. Checks out the repo, installs Python packages, runs `build.py`.
2. If `site/offices.geojson` changed, commits it. Git history becomes a free change log:
   `git log -p site/offices.geojson` shows every office that opened, moved, or closed, by date.
3. Publishes `site/` to GitHub Pages.

If the download comes back with fewer than 500 offices, `build.py` exits with an error and the
live site keeps yesterday's data.

## District boundaries

The first build downloads the Census Bureau's 2024 cartographic boundary file for the 119th Congress
(`cb_2024_us_cd119_500k.zip`, about 8 MB), simplifies it to roughly 300 m detail, and caches it in
`data/cd119.geojson`. Later builds reuse the cache and only refresh who represents each district,
so vacancies and special elections show up the next night.

- To re-download the shapes (for example for the 120th Congress), delete `data/cd119.geojson`, change
  `DISTRICTS_URL` in `build.py`, and run the build.
- If the Census site is down, the build skips districts and still updates the offices.
- Several states redrew their maps during 2025-26 for the next election. Members serving now still
  represent the 119th Congress lines, which is what this map shows.

## Things to know

- **Scheduled runs are disabled after 60 days without repo activity** (a GitHub rule for public repos).
  The nightly data commits count as activity whenever offices change; if a run ever stops,
  re-enable it on the Actions tab or push any commit.
- **Schedules can run late** at busy times; that's why the cron is at :17, not :00.
- **Map tiles** come from OpenStreetMap's free servers, fine for modest traffic. For heavy traffic,
  switch the `L.tileLayer` URL to a provider with an API key.
- **Custom domain**: Settings → Pages → Custom domain, plus a CNAME record at your DNS host. HTTPS is free.
