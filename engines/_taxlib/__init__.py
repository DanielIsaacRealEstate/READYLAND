"""Shared helpers for the tax-delinquent engines (Lake + Lee county-taxes.net).

Platform facts proven live on 2026-12-07:
  * county-taxes.net (Grant Street "GovHub") sits behind Cloudflare Turnstile.
    Scrapling StealthySession with a persistent profile solves it; the solved
    cookies are then good enough for plain HTTP requests.
  * account search is an Algolia index ("fl-<county>.property_tax", app
    0LWZO52LS2) reachable WITHOUT the Cloudflare wall (a Referer header is
    required).  It maps parcel -> account uuid + owner + situs address.
  * the account data page is the "iframe-taxsys" route, keyed by base64 of
    "<kind>:real_estate:parents:<uuid>".  It renders owner, situs, amount due
    and the full per-year bill history (paid / unpaid, receipt #).
  * each bill has a /print URL that returns a real PDF tax bill.
  * Lake tax-deed status: lake.realtdm.com public case search (no login, no CF).
"""
