# Getting phones without paid tools - Lee & Lake (Ready Land Buyers)
Checked Dec 6, 2026. Prices are list prices; nothing was bought.

## Every day, in this order
1. **Pull filings, then run the skip trace engine.** Double-click
   `Desktop\READYLAND\engines\skiptrace_courtdocs\SKIP TRACE COURT DOCS.bat` -> option 1 (or the command center ->
   Skip trace). Open each lead's `SKIPTRACE.md`. It lists, with file + page:
   - family phones and personal emails printed in the filings (waivers, pro se forms, affidavits, service lists);
   - every heir's name, relationship and **mailing address** (found in 99 of 125 Lee probate leads);
   - the estate attorney's phone (94 of 125) - the attorney can pass an offer to the personal representative.
2. **Heirs with an address but no phone -> Tracerfy** (when $20 is available): upload name + address CSV,
   **$0.02 per hit, misses free, credits never expire**. 100 heirs is about $2. Cheapest real fix by far.
3. **Florida voter file (free)** - phone + email fields for many voters. Load it once a month (menu 5);
   the engine then adds VOTER_FILE phones to heirs who live in Florida and to people living at the decedent's address.
4. **Mail** the heir address from step 1 when no phone is found.
5. People-search websites only with a US home/ISP IP (see below).

## Free / public sources
| Source | What it gives | How | Cost / update |
|---|---|---|---|
| Court filings (your clerk logins) | Heir names, addresses, sometimes phones/emails, attorney | Engine scans every PDF (OCR for scans) | Free, daily |
| **FL voter extract** | Name, address, DOB, **daytime phone, email** (fields 35-38) | Email VoterExtract@dos.fl.gov with name, phone/email and a **US mailing address**; ask for a *standing request* (all monthly disks to Dec 31). Next release **Dec 16, 2026** (request at least 24 h before). Disk is mailed or picked up in Tallahassee; not online. | **$0**, monthly |
| FL voter file mirror | Same, older | archive.org item `florida-voter-extract-august-2022` (761 MB, Aug 2022). flvoters.com mirror is dead (404). | Free, stale (2022) |
| Lee / Lake Supervisor of Elections | County voter list | Ask the county SOE office | Small fee varies |
| Texas voter file | Not useful: SOS file needs a notarized **no-commercial-use** affidavit ($75 deposit; county lists similar). Out of scope (Lee/Lake only). | - | - |
| Obituaries (legacy.com, funeral homes) | "Survived by" names + their cities | Engine `--online` tries legacy.com via Scrapling; slow and hit-or-miss | Free |
| Sunbiz (FL Division of Corporations) | Companies an heir/petitioner runs, principal address | Officer search; engine reaches it through Scrapling StealthyFetcher (Cloudflare) | Free |
| Clerk case party addresses | Party mailing addresses on the case | Already in the filings / case detail pages | Free |

## Why the people-search sites block you
TruePeopleSearch, FastPeopleSearch and CyberBackgroundChecks sit behind Cloudflare and reject data-center IPs
(Windscribe/Urban VPN) and non-US traffic. Tested today: from a data-center IP both return "Sorry, you have been
blocked" even with browser impersonation. A stealth browser (Camoufox / Scrapling) fixes the fingerprint, not the IP.

**Cheapest real fix:** one US *static ISP* IP, used in one browser profile (FoxyProxy) or as `--proxy` in the engine:
- IPRoyal ISP: **about $2.70-$4.00 per IP per month** (1 IP; $1.80 for a 24-hour trial IP).
- Webshare static residential: from **$6/month for 20 IPs** (shared). Decodo ISP ~ $3.33/IP.
- Rotating residential per GB (IPRoyal ~$7/GB small packs, Webshare ~$3.50/GB) - manual browsing uses 1-3 GB/month.
- Free route: none reliable. Only a real US home connection works free (e.g. Stan's PC via remote desktop).

## Pay-per-hit skip tracing (no subscription) - for when cash comes in
| Service | Price |
|---|---|
| **Tracerfy** | $0.02/hit normal (name+address), $0.04 address-only, misses free, $20 min top-up |
| Skipmatch | ~$0.03/record |
| Propelio (free plan) | $0.10/trace |
| REISkip | $0.15/match, 50-match minimum |
| Skip Genie | $58/mo incl. 100, then $0.17 |
| BatchSkipTracing | now BatchData, plans from $2,000/mo - skip |

## GitHub / open-source worth using
- **Scrapling** (D4Vinci/Scrapling, ~108k stars) - in the engine: fast Fetcher + StealthyFetcher (Camoufox) with Cloudflare solve.
- **Camoufox** (daijro/camoufox) - anti-detect Firefox; installed on the PC (v0.4.11).
- **SeleniumBase UC mode**, **zendriver**, **botasaurus** - alternatives for Cloudflare pages.
- People-search scrapers (batuzyn/fastpeoplesearch-scraper, truepeoplesearch-scraper on PyPI) - all still need a US
  residential IP; not worth adding before the proxy exists.
- usaddress / probablepeople (datamade) - could improve address/name parsing later.
