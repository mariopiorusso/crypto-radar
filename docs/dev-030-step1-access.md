# DEV-030 step 1: announcement-history access check (2026-12-22)

Rule: free, keyless, at least 2 years of minute-timestamped history, no login, no breaking a site's terms or robots rules.
All checks were plain GET requests with the generic User-Agent `research-script/1.0 (offline academic research; generic client)`.

| Source | What was checked | Keyless | Minute timestamps | >= 2 years | Allowed for an automated client | Used |
|---|---|---|---|---|---|---|
| Binance announcement CMS JSON (`www.binance.com/bapi/composite/v1/public/cms/article/list/query`, catalog 48 "New Cryptocurrency Listing") | one request for 5 items: HTTP 200, JSON with `releaseDate` in ms | yes | yes | not checked further | **No**: `www.binance.com/robots.txt` (saved 2026-12-22) has `Disallow: */bapi/` under `User-agent: *` | **No** |
| Binance official Telegram channel, public web preview `https://t.me/s/binance_announcements` | pages of 20 posts, paginated with `?before=<post id>` | yes (no login, no Telegram API key) | yes, `<time datetime>` to the second, UTC | yes: post 78 is 2017-10-28, latest 2026-12-22 (~9,260 posts) | `https://t.me/robots.txt` returns 404 (no robots rules); the `/s/` preview is Telegram's public, logged-out channel view. Fetched at 1 request/second | **Yes** (sole source) |
| Upbit notices JSON (`api-manager.upbit.com/api/v1/announcements`) | one request: TLS certificate chain failed to verify from this machine, so no data was read | yes | (listed_at timestamps, per public docs; not verified) | not verified | **No**: `upbit.com/robots.txt` has `User-agent: *` / `Disallow: /` | **No** |
| Coinbase (asset-listing posts on X `@CoinbaseAssets`; Coinbase blog) | not fetched: X requires login to read history; the blog dates posts by day, not minute | X: no | blog: no | - | X: login needed | **No** |

**Disclosure about the Binance `bapi` and Upbit requests:**
- Each was a single one-off access probe, sent before or despite the site's robots.txt disallow rule. Robots.txt should have been checked first.
  - Binance `bapi`: one GET for 5 items.
  - Upbit: one GET. Its TLS handshake failed, so no content was received.
- No data from either probe was saved for analysis or used anywhere in DEV-030. The event list comes only from the Telegram preview pages.
- No further requests were made to either endpoint. No analysis code calls them: a search of the repository's `*.py` files finds no `bapi` or `upbit` URL.

**Result:** a free, keyless, minute-timestamped history of at least 2 years exists for **Binance only** (Telegram preview, 2017-10 onwards).
No usable source was found for Upbit or Coinbase within the rules, so the "drift by exchange" comparison can only cover Binance; it is reported by announcement type instead (futures, margin, spot listing).

Known limitation of the source: the Telegram post time is the event time t0. It may lag the website announcement by seconds to minutes. That makes entries later, which makes the test slightly conservative for a scanner that reads the website feed.
The channel carries spot listings and margin additions over the whole period. Futures launch posts appear only in some years (counts in `docs/dev-030-events-freeze.json`).
