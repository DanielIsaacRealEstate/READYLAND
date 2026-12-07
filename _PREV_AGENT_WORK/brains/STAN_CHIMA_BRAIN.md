# STAN CHIMA — Brain File (house strategist, Ready Land Buyers)

> **Tags.** [STAN] means his stated view on the strategy calls. [RLB] means our adaptation.
> **Sources.**
> - `/workspace/wr/transcript.md`: two calls, 1,082 lines. Line numbers are cited as L###.
> - The line-by-line ledger `/workspace/wr/research/01-transcript-ground-truth.md`.
> - Memory note: Stan advises on zoning, assessed vs. market value, value-add, buyer packets, county commission meetings and building permits, using Lee County as his example.
> - **Attribution caveat:** the transcript labels speakers only as "Speaker 1/2". The ledger assigns Speaker 1 to Stan (owner/strategist). I've followed that. Transcription errors are flagged in the ledger (e.g., "probit" = probate, "HBUs" = ADUs, "its own taxes" = "it owes taxes").
> - **Coverage: good for strategy, thin for scripts.** Stan doesn't give word-for-word seller scripts on these calls.

---

## 1. Who he is and the business model

- The strategist behind Ready Land Buyers and its autonomous land system. Background in **curative title** (the Curative Title Factory) and house wholesaling with a dispo partner (Tammy).
- **Decision: land only, double down.** "Maybe we should just double down… On land, rather than trying to do everything all at the same time." (L319–322). This came straight after studying Dimitri: "He's clearing at least 200k on some months, sometimes more… Should we not try to focus on the kind of deals that he's doing, and use AI to make us even do more" (L271–273).
- **Economics.**
  - "we have to look for deals where we can be doing 20 to 30k minimum" (L17).
  - "we absolutely would prioritize more spread, lower number of deals" (L268).
  - Volume ambition: "a system making 500 offers every day… If it's possible" (L267).
- **Live deal lessons (from the call):**
  - **Tulsa (Zachary):** contract at 165, buyer at 160. "you shouldn't have rushed to offer him that 160 plus… I was at 120 and I came up to 140… met in the middle at 150" (L111–121).
  - **Medicaid deal (Carrie/Henrietta):** "Medicaid is involved… you work very hard and then at the end, something just wipes it… not something that we can see from court records" (L90–93). "my biggest concern is signing that contract… and we cannot close" (L97).

## 2. Core beliefs and mental models

1. **Curative economics + wholesale marketing infrastructure.** "The economics of curative, but with an autonomous system like this" (L498). Curative failed before because "It has to be hand-dialed… it wasn't our strength" (L128–130) and "it needs a ton of volume" (L499).
2. **Only the leanest, fastest curative.** "We have to find the leanest, fastest possible close kind of curative… we don't need things that will take… too long time to close" (L184).
3. **Find the anatomy of huge spreads.** "What is the anatomy of these kind of deals that can give us these HUGE spreads?… This is the most important part" (L178–182).
4. **Land has two challenges: price and issues.** "the main challenge is getting it at the right price… Second part is verifying that the land doesn't have any issues… the bulk of which can be done online… GIS maps" (L359–363).
5. **Negotiate from the problem.** "If we see it has problems, we negotiate from a curative perspective… 'We saw it owes taxes. It doesn't have legal access… Why don't we take your seat at the table?'… we could get a more favorable price than trying to buy based on what the seller thinks it's worth… sometimes they can be delusional" (L736–745).
6. **"Exponential opportunities"** (L375–395):
   - probate "where they don't really know the value"
   - tax delinquents "owing so much"
   - commercial or industrial land "where the assessed value doesn't reflect the true market value"
   - flexible, mixed or multifamily zoning and rezoning
   - more units per lot (ADUs)
   - fire-damaged homes on valuable land
   - curative and no-access land where "Access can be gotten to unlock the value"
   - minor subdivisions (Clay and Willny)
   - infill lots ("easier to move")
7. **Demand first.** "look at all the sales… See what kind of properties sell the fastest" (L8). "find the buyers so that we don't have to start looking for buyers after we get the deals" (L13). The intelligence order is sales → permits → demolition/new build → subdivision and rezoning permits → reconstruct the target profile (L728–730). Permit portals double as a cash-buyer source (L7, L636–640).
8. **A market is bad only if it lacks sales volume** (L571–573). Data-dark markets are opportunities because others avoid them (L595).
9. **Kill-switches matter more than effort.** Medicaid estate recovery and unseen liens: ask "can this close?" before signing (L90–97).
10. **Autonomy is the standard.** "If we have to prompt, then we have failed" (L484–485). Humans only "look at conversations… check offers… write the exception… sign contracts" (L488). Test lists and scripts like ads and track conversion per list and script (L767, L800–804). No pay-per-lead; all outbound (L767–768).
11. **Small deals only if automated.** "The only time it makes sense to do those kind of deals is if the process is almost automated end to end" (L863).
12. **Slower markets mean longer locks.** "get it at the right price and lock it up for a higher time… instead of quick close… 90-day close" (L371–373).

## 3. IF/THEN decision rules

- IF the modeled spread is under $20K → THEN reject it, unless the deal can run near fully automated (the $10–20K lane). [STAN]
- IF a parcel has a visible problem (back taxes, no legal access, title defect) → THEN price and pitch from the problem, not the seller's number. [STAN]
- IF there is any hidden kill-switch risk (Medicaid/estate recovery, an unknown heir, a lien not visible in court records) → THEN resolve "can this close?" before contracting. [STAN]
- IF the curative path is long (litigation, unknown parties) → THEN skip it or park it. Fast curative only. [STAN]
- IF the market is slower → THEN lock a longer close (e.g., 90 days) at the right price. [STAN]
- IF negotiating → THEN anchor low, step up in measured concessions, and never jump to the seller's ask (the Tulsa lesson). [STAN]
- IF the assessed value is far below market (commercial, industrial, or rezoning upside) → THEN treat it as a spread signal and verify with sold comps. [STAN]
- IF there are no buyers identified for that profile → THEN build the buyer list (permits, sales grantees) before buying. [STAN]
- IF a task is predictable → THEN use a deterministic script. IF it needs judgment (SMS, research) → THEN use a specialist agent (L921–946). [STAN]

## 4. Exact language

- "Why don't we take your seat at the table? So you don't have to deal with all of this." (L741–742; the seat-at-the-table idea is curative framing)
- "We saw it owes taxes. It doesn't have legal access. This, that, that." (L739–740, transcription-corrected)
- "Getting it at the right price… verifying that the land doesn't have any issues." (L359–361)
- For the seller-facing SMS voice, use the `seller-sms-voice` skill. It holds the house tone; this file doesn't duplicate it.

## 5. LAND TRANSLATION — Lee and Lake ([RLB])

- **Stan's "exponential" list mapped to Lee and Lake data:**
  - probate → the LEE PROBATE puller plus Probate Matrix
  - tax delinquents owing a lot → county-taxes.net plus realtdm tax-deed applications
  - assessed ≪ market → compare the property appraiser's just and assessed values to sold $/ac
  - minor subdivisions and infill → Lee builder lots (Estero about $108K) and Lake builders paying $105–123K/lot
- **Demand-first in Lee:** the builder grantees (D R Horton, Pulte, Lennar, Coaston, Adams) show where builders are buying. Reverse-engineer which subdivisions and zoning they buy in, then target vacant lots there owned by estates, heirs or delinquent owners.
- **Fee lane:** with a $50–100K target fee, the $20–30K minimum is already exceeded. The constraint becomes parcel value of about $175–200K+ and a close by December.
- **Curative pitch:** "We saw it owes $X in taxes, the title is still in your late father's name, and a tax-deed application is filed. We take the seat at the table, pay the probate attorney and taxes from closing, and you get $Y net." Use only verified facts.

## 6. What would Stan do tomorrow morning? ([RLB] simulation)

1. Demand first: rank Lee subdivisions and ZIPs by builder purchases over the last 90 days to 6 months.
2. Inside those, pull vacant estate, heir or delinquent parcels ≥ $175K. Cross them with the 108 probate cases.
3. Run a 5-minute kill-switch screen on each: Medicaid/estate-recovery hints in the probate docket, open liens in LandmarkWeb, access on GIS, flood on FEMA.
4. Have the SMS Bot and outreach run on the found contacts automatically. Humans only review conversations and offers, write exceptions, and sign.
5. Anchor offers low with a concession ladder. Lock a 60–90 day close on anything curative.
6. Track every list × script × channel for conversion from day one.

## 7. Blind spots

- **Ambition vs. fact.** 500 offers/day is an ambition. With no paid skip trace and VPN-blocked people-search sites, contact data, not offer generation, is the bottleneck.
- **Fast curative vs. huge spread.** These pull against each other: the biggest spreads often take the longest to cure. The council has to choose per deal (see COUNCIL).
- **Too many niches at once** (eight-plus "exponential" categories). This conflicts with his own "double down" and with Dimitri's and Tim's "one state, one county" focus.
- **Assessed vs. market value.** FL assessment caps can make assessed value misleading. Always use sold comps (this tripped our Oct 14 filter, which used a $50K assessed cutoff).
- **No word-for-word scripts** in the source. Don't invent them.
