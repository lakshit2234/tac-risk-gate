# Web dashboard (static page)

A small static page that shows the live paper-trading gate status. **It is a prototype under paper validation. It is not a validated gate, not a signal, not a prediction and not financial advice.** No real money is involved.

## What it shows

- **Status cards** for R1 volatility (long and short, same state), R4 cascade long and R4 cascade short: the state (Clear, Caution, Stay out), a plain-words reason, and the current value against the two cut-offs. Clear means no rule fired. It does not mean safe.
- **Paper progress:** start, days elapsed of 56, earliest end date, rows logged against rows expected, data completeness.
- **Timeline:** per gate and side, the worst state in each hour across the paper period.
- **Shares table:** share of time in caution and in stay out (all rows, last 7 days, last 24 hours) and the kill-rule check (stay out above 50 percent).
- **Pre-registered rules** in plain words, copied from `docs/paper_success_criteria.md`, and the **risks and limits** copied from `README.md`.
- A **snapshot age** computed in the browser, with a warning if the snapshot is older than 60 minutes. It is a snapshot, not a live feed.

## What it does not claim

No skill, edge, accuracy or profit. It does not match episodes or measure capture, and it does not say whether the gates work. That is judged once, at the end of paper trading, by `docs/paper_success_criteria.md`. A "Clear" card is not a go signal.

## How it works

1. The exporter `src/tacgate/gate/export_site.py` reads `data/paper/paper_start.json`, `data/paper/gate_states.csv` and `config/frozen_gate_v0.json` (read only) and writes one file, `site/data/status.json`, with a fixed whitelist of fields. It reads nothing from `data/raw`, `data/processed` or the recorder, and no date earlier than the paper start. It refuses to export if the spec hash differs from `paper_start.json`, from `docs/frozen_gate_v0.md` or from any logged row.
2. The page (`site/index.html`, `styles.css`, `app.js`) is plain HTML, CSS and JavaScript. No framework, no build step, no external request of any kind: the only request is the page's own `data/status.json`. Text is set with `textContent` only.
3. `site/_headers` sets `X-Robots-Tag: noindex, nofollow`, a strict Content-Security-Policy, `nosniff` and `no-referrer`. The page also carries a `noindex` meta tag.

`site/data/status.json` is **git-ignored** and is never committed. No fake or demo data is stored in the repo.

A 24-hour or 7-day share is exported only when the paper period spans the window and at least 95 percent of that window's decision times are logged; otherwise it is `null` and the page says "not enough rows".

## Preview on your PC (Windows)

Browsers block `fetch` from `file://`, so open the page through a small local server.

```powershell
cd "D:\TAC GATE\tac-risk-gate"
python -m tacgate.gate.export_site          # writes site\data\status.json
cd site
python -m http.server 8000
```

Then open `http://localhost:8000` in a browser. Stop the server with Ctrl+C. The exporter only reads the paper log; it does not touch the recorder or the runner.

## Deploy with Netlify drag and drop

1. Run the exporter (above) so `site\data\status.json` exists.
2. Sign in to Netlify and choose to add a new site by deploying manually (Netlify also has a "Netlify Drop" page).
3. If you upload a zip instead, **create the zip outside the `site` folder** (for example in `D:\TAC GATE\`), never inside it. A zip inside `site` would be uploaded with the page and be publicly downloadable; `site/*.zip` is git-ignored as a second safety net. Otherwise drag the whole `site` folder (the folder itself, with `index.html`, `_headers` and `data\status.json` inside) into the upload box.
4. Netlify gives the site a link. Open it and check that the cards and the snapshot age appear. Netlify reads `_headers` automatically.

## Update

Deploy the site once (Netlify's free plan allows only about 20 production deploys a month, so do not redeploy for data). After that the page updates itself: it fetches `status.json` from a small public data repo every minute, and the **publisher** on the laptop pushes a fresh `status.json` to that repo every 5 minutes. See `docs/live_publishing.md`. The `data/status.json` that came with the deploy is only a one-time fallback if the remote file cannot be fetched. The snapshot age and the runner age on the page tell a visitor how old the data is.

## Privacy

- **Anyone with the link can see the page.** `noindex` asks search engines not to list it; it does not hide it.
- Nothing secret is in it: states, shares, the spec hash and the paper dates. No key, no raw klines, no recorder data, no holdout data.
- Do not put anything else into the `site` folder before you deploy it.
