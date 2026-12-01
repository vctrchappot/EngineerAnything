# Cost and sourcing

Qualify parts by manufacturer, MPN, assembly footprint, lifecycle, package, approved alternatives and actual stock at planned quantities. Record seller, currency, URL, timestamp, quantity tiers, stock, minimum order, pack size and lead time. Treat samples, advertised starting prices and unconstrained volume quotes appropriately. Never substitute a supplier's catalog number for an MPN.

Run `python3 scripts/engineer.py cost PROJECT/cost.json` from the skill root. Extend the input from the [cost template](../assets/project/cost.json). Enter quantities for the entire requested build including spares and expected scrap. Use the price tier for the rounded purchasing quantity. Record setup, fabrication, assembly, home materials including support and waste, shipping, taxes, duties, consumables and accessories. Add attributable machine or labor cost when within scope. Use one currency and record the exchange-rate source for converted lines. A missing mandatory price leaves the budget result unknown rather than zero.

For outsourced fabrication, preflight against the chosen vendor's current capabilities before seeking a quote. Retain BOM variants, stack-up, process options, drawing and revision. Require authorization before sending private files or placing orders.
