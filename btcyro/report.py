"""Render a self-contained HTML report, with no external services or assets."""
from html import escape

LABELS = {"unweighted": "Unweighted", "quality_only": "Quality only",
          "simulated_provenance": "Simulated provenance",
          "shuffled_provenance": "Shuffled provenance"}


def table(headers, rows):
    def cells(tag, values):
        return "".join(f"<{tag}>{escape(str(v))}</{tag}>" for v in values)
    return ("<div class='table'><table><thead><tr>" + cells("th", headers) +
            "</tr></thead><tbody>" +
            "".join("<tr>" + cells("td", row) + "</tr>" for row in rows) + "</tbody></table></div>")


def render(bundle):
    y, integrity, irrigation = (bundle[key] for key in ("yield", "integrity", "irrigation"))
    forecast = table(["Training labels altered (mean)", *LABELS.values(), "Same-input persistence", "Provenance − quality"],
                     [[f"{row['mean_actual_fraction']:.1%}",
                       *(f"{row['mean_test_mae_kg_ha'][mode]:.1f}" for mode in LABELS),
                       f"{row['same_input_persistence_mean_test_mae_kg_ha']:.1f}",
                       f"{row['paired_provenance_minus_quality_kg_ha']['mean']:+.1f}"]
                      for row in y["summary"]])
    checks = table(["Verification", "Case", "Verdict", "Accepted rows", "Fallback", "Downstream MAE"],
                   [[run["strategy"].replace("_", " "), case["case"].replace("_", " "),
                     case["verdict"].replace("_", " "), f"{case['coverage']}/{case['supplied_rows']}",
                     "Yes" if case["fallback_used"] else "No", f"{case['downstream_mae_kg_ha']:.1f}"]
                    for run in integrity["results"] for case in run["cases"]])
    water = table(["Stage", "Demand (mm)", "Rain (mm)", "Allocated (mm)", "Equal split (mm)"],
                  [[s["name"], s["assumed_demand_mm"], s["assumed_effective_rain_mm"], s["applied_mm"],
                    s["equal_mm"]] for s in irrigation["stages"]])
    n = y["split"]["test"]
    baseline = y["baseline"]["test"]["mae_kg_ha"]
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>BT-CYRO | Research run</title><style>
:root{{color-scheme:light;--ink:#152921;--forest:#174e3a;--ground:#f5f6ee;--edge:#d7e0d5}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--ground);color:var(--ink);
font:16px/1.6 system-ui,sans-serif}}header{{background:var(--forest);color:white;padding:3rem max(1.2rem,calc((100vw - 72rem)/2))}}
main{{max-width:74rem;padding:1rem;margin:auto}}section{{background:white;border:1px solid var(--edge);
border-radius:1rem;padding:clamp(1rem,3vw,2rem);margin:1rem 0}}h1{{font-size:clamp(2.6rem,7vw,5rem);margin:0;letter-spacing:-.05em}}
h2{{margin:.2rem 0;font-size:1.6rem}}header p{{margin:.4rem 0}}.tag{{font-size:.76rem;font-weight:700;
letter-spacing:.12em;text-transform:uppercase;color:#336951}}header .tag{{color:#d9f6db}}.table{{overflow:auto}}
table{{width:100%;border-collapse:collapse;font-size:.92rem}}th,td{{text-align:left;padding:.65rem;border-bottom:1px solid var(--edge)}}
th{{background:#edf4ed}}code{{overflow-wrap:anywhere}}footer{{padding:1.5rem}}
</style></head><body><header><p class="tag">Agricultural research prototype</p><h1>BT-CYRO</h1>
<p>District rice-yield replay, data-integrity checks, and a water-budget demo.</p></header><main>
<section><p class="tag">Historical observations · Simulated corruption</p><h2>01 / District yield benchmark</h2>
<p>2013–2015 holdout: {n:,} rows. Frozen district persistence baseline: {baseline:.1f} kg/ha MAE.
The table reports mean test MAE (kg/ha); lower is better.</p>{forecast}
<p>These are post-monsoon hindcast results. Reporting batches and alerts were simulated;
differences do not establish real-world provenance gains.</p></section>
<section><p class="tag">Synthetic payloads</p><h2>02 / Data integrity</h2>
<p>Signatures protect recorded bytes, not the truth of what was signed. Historical checkpoints must be
obtained independently for the history check to add trust. MAE uses the explicit fallback on rejection.</p>
{checks}</section>
<section><p class="tag">Illustrative allocation · Not farm advice</p><h2>03 / Irrigation budget</h2>
<p>{irrigation['used_mm']} of {irrigation['budget_mm']} mm allocated.
Toy utility: {irrigation['score']:.2f} vs {irrigation['equal_allocation_score']:.2f} for the equal split.</p>
{water}<p>Assumed rainfall, demands and stage importance; no soil-water or agronomic validation.</p></section>
<footer><strong>Panel SHA-256</strong> <code>{escape(y['data_sha256'])}</code></footer></main></body></html>"""
