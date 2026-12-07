#!/usr/bin/env python3
"""Enrich ALL active counties (bbox_90d>=1) so no empty enrichment columns remain."""
import land_harvest_browser as H
H.CUTOFF=1  # enrich everything with any activity
b=0
while True:
    n=H.passB_batch(150)
    if not n: break
    b+=1
    print("=== enrich batch",b,"done (",n,"counties) ===",flush=True)
open("out/ENRICH_DONE.flag","w").write("done")
print("ENRICH ALL DONE",flush=True)
