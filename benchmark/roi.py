"""ROI model for one HIS vendor. Every assumption is a named parameter; change them and re-run.

Run: python3 benchmark/roi.py [--auto 0.6 --auto-precision 0.95 --reuse 0.6]
"""
import argparse

ap = argparse.ArgumentParser()
ap.add_argument("--sites", type=int, default=30, help="hospital installations of the vendor")
ap.add_argument("--rate", type=float, default=45.0, help="loaded engineer cost EUR/h (CEE)")
ap.add_argument("--lab-items", type=int, default=750, help="local lab catalogue per site (MIMIC-III: 753)")
ap.add_argument("--drug-items", type=int, default=1500, help="local drug catalogue per site")
ap.add_argument("--other-items", type=int, default=300, help="dosage patterns, units, diagnosis variants")
ap.add_argument("--min-manual", type=float, default=4.0, help="minutes per item, manual mapping incl. lookup")
ap.add_argument("--min-check", type=float, default=1.0, help="minutes per item, second-person check (manual)")
ap.add_argument("--fixed-site-h", type=float, default=60, help="per-site hours for connection, testing, sign-off")
ap.add_argument("--build-h", type=float, default=1000, help="one-time hours to build PS export + validation + CE docs")
ap.add_argument("--build-h-tool", type=float, default=350, help="one-time hours with our builder/validator/report")
ap.add_argument("--auto", type=float, default=0.55, help="share of items the LLM proposes with conf>=0.9 (benchmark)")
ap.add_argument("--sec-confirm", type=float, default=15, help="seconds to confirm a high-confidence proposal")
ap.add_argument("--min-review", type=float, default=2.0, help="minutes for an uncertain item in the review queue")
ap.add_argument("--reuse", type=float, default=0.6, help="share of values at site 2+ already covered by vendor rules")
ap.add_argument("--price-platform", type=float, default=30000, help="EUR/year platform licence")
ap.add_argument("--price-site", type=float, default=3000, help="EUR one-time per site onboarding")
ap.add_argument("--price-site-year", type=float, default=2400, help="EUR/year runtime per site")
ap.add_argument("--years", type=int, default=3)
ap.add_argument("--drift-h-manual", type=float, default=4.0, help="h/site/month to map new codes/drugs by hand")
ap.add_argument("--drift-h-tool", type=float, default=0.5, help="h/site/month with the drift review queue")
a = ap.parse_args()

items = a.lab_items + a.drug_items + a.other_items
manual_site_h = items * (a.min_manual + a.min_check) / 60 + a.fixed_site_h
manual_total_h = a.build_h + a.sites * manual_site_h


def tool_site_h(covered: float) -> float:
    todo = items * (1 - covered)
    return (todo * a.auto * a.sec_confirm / 3600 + todo * (1 - a.auto) * a.min_review / 60 + a.fixed_site_h * 0.6)


tool_total_h = a.build_h_tool + tool_site_h(0.0) + (a.sites - 1) * tool_site_h(a.reuse)
manual_total_h += a.drift_h_manual * 12 * a.years * a.sites
tool_total_h += a.drift_h_tool * 12 * a.years * a.sites
cost_manual = manual_total_h * a.rate
cost_tool_labour = tool_total_h * a.rate
price = a.price_platform * a.years + a.price_site * a.sites + a.price_site_year * a.sites * a.years
saving = cost_manual - cost_tool_labour

print(f"Items per site: {items}")
print(f"Horizon {a.years} y, {a.sites} sites, maintenance included")
print(f"Manual:   {manual_site_h:7.0f} h/site, total {manual_total_h:8.0f} h = EUR {cost_manual:10,.0f}")
print(f"With us:  site1 {tool_site_h(0):5.0f} h, site2+ {tool_site_h(a.reuse):5.0f} h, total {tool_total_h:8.0f} h = EUR {cost_tool_labour:10,.0f}")
print(f"Labour saved: {manual_total_h - tool_total_h:,.0f} h = EUR {saving:,.0f}  ({100 * saving / cost_manual:.0f} %)")
print(f"Our price over {a.years} years: EUR {price:,.0f}")
print(f"Vendor net benefit: EUR {saving - price:,.0f}; ROI = {(saving - price) / price:.1f}x; "
      f"calendar time per new site ~{tool_site_h(a.reuse) / 6:.0f} days vs ~{manual_site_h / 6:.0f} days (6 h/day)")
