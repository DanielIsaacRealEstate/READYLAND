# Land market study - FL portal counties (Dec 6, 2026)

**Data.** Every number comes from rows saved in `LAND_MARKET.xlsx`:
- **Sold:** the FL DOR 2026 Final sales file (SDF), RAW_SOLD_FL tab. These are arm's-length vacant-land deeds from Mar to Aug 2026, with parcel, price, acres and buyer.
- **Active:** LandWatch county search totals by acreage band, with the page URL saved. The listing rows with links are in the RAW_LANDWATCH_ACTIVE tab.
- **Sell-through** = sold in the last 90 days ÷ (sold in the last 90 days + LandWatch active). Recorder sales include off-market deals, so read this as an absorption index.

## Top 5 to start in December
1. **Lee.** It has the deepest market: 231 sales at $151K or more in 180 days, and 623 lot sales in 90 days. It also has the most builder lot buying (permit depth 0.92). Acreage is slow (2.7% sell-through), so make acreage offers at the low end of the range.
2. **Lake.** It is the best acreage market. 1-5 ac lots have a median sale of $173K, and 43 sales in 180 days were at $151K or more. 5-20 ac median is $330K. Acreage sell-through is about 10%. Builders are active here too.
3. **Marion.** It has the most acreage volume: 202 acreage sales in 90 days and a 15.5% sell-through. The prices are low ($60K for 1-5 ac, $142K for 5-20 ac), so the $50K deals are only in 5-20 ac and multi-lot buys.
4. **Duval.** 1-5 ac sells at a median of $152.5K with about 10% sell-through, and builders are present.
5. **Hernando or Citrus.** Acreage moves fast here (15-21% sell-through), but prices are low. Most deals will be $10-20K spreads. Go after 5-20 ac parcels (median $200K) to reach a $50K spread.

Hillsborough has high prices ($280K median for 1-5 ac) but sells slowly (6%), so keep it as the next pick after these five.

## Spread math
- **Formula:** buy at 30-50% of retail (40% in the middle), resell at about 75% of retail, minus about $3K in costs. The spread comes to about 35% of retail minus $3K.
- **What it takes to reach $50K:** a retail value of about **$151K per deal**.
- **Single lots** at $20-40K give only a $4-11K spread.
- **Where $50K+ is realistic:**
  - Lee and Lake, 1-5 and 5-20 ac
  - Hillsborough and Duval, 1-5 ac
  - Marion, Hernando and Citrus, but only 5-20 ac
  - Multi-lot packages in any county

## Gaps (stated, not estimated)
- **No days on market from county data.** It is available only from the stale engine (Zillow) for Lee and Lake.
- **Sold-to-list** comes only from a few LandWatch sold rows (RAW_LANDWATCH_SOLD_6M tab).
- **Realtor.com and Redfin refused the PC,** even through Scrapling's stealth browser. Captchas were not solved. Zillow works.
- **TX:** Texas does not disclose sale prices, so there are no prices. Tarrant and Dallas have no deed data. Hays data is stale and Ellis data is broken.
- **The rest of the top 60 is not studied here.** The LandWatch pull for those counties has small page caps and was not merged.
- **Seminole is thin:** 6 lot sales and 2 acreage sales in 90 days.
