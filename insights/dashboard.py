"""One static HTML page: each business question, its answer in one sentence, a chart and the rows.

No JavaScript and no external files, so the page can be emailed or opened offline.
"""

from html import escape

BAR_COLOR = "#2f6f5e"


def bars(rows, label_col, value_col, unit=""):
    if not rows:
        return "<p>No data.</p>"
    top = max(r[value_col] for r in rows) or 1
    height, gap, label_w, bar_w = 22, 8, 210, 360
    svg_h = len(rows) * (height + gap)
    parts = [
        f'<svg role="img" viewBox="0 0 {label_w + bar_w + 90} {svg_h}" width="100%" '
        f'style="max-width:700px" aria-label="bar chart">'
    ]
    for n, r in enumerate(rows):
        y = n * (height + gap)
        w = max(2, r[value_col] / top * bar_w)
        value = f"{unit}{r[value_col]:,.2f}" if unit else f"{r[value_col]:,}"
        parts.append(
            f'<text x="{label_w - 8}" y="{y + 15}" text-anchor="end" font-size="13">{escape(str(r[label_col]))}</text>'
            f'<rect x="{label_w}" y="{y}" width="{w:.1f}" height="{height}" rx="3" fill="{BAR_COLOR}"/>'
            f'<text x="{label_w + w + 6:.1f}" y="{y + 15}" font-size="13">{value}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def table(answer):
    head = "".join(f"<th>{escape(c)}</th>" for c in answer["columns"])
    body = "".join(
        "<tr>" + "".join(f"<td>{escape('' if v is None else str(v))}</td>" for v in row) + "</tr>"
        for row in answer["rows"]
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def headline(answer):
    rows, cols = answer["rows"], answer["columns"]
    if not rows:
        return "Nothing to report."
    r = dict(zip(cols, rows[0], strict=True))
    match answer["id"]:
        case "revenue_by_channel":
            total = sum(x[cols.index("revenue")] for x in rows)
            return (
                f"{r['channel']} brings the most paid revenue: ${r['revenue']:,.2f} of ${total:,.2f} "
                f"({r['revenue'] / total:.0%}), in {r['orders']} orders."
            )
        case "unpaid":
            total = sum(x[cols.index("pending")] for x in rows)
            return f"${total:,.2f} is still unpaid, most of it from {r['channel']} (${r['pending']:,.2f})."
        case "top_products":
            return f"{r['product']} earns the most: ${r['revenue']:,.2f} from {r['units']} units."
        case "inquiry_topics":
            unanswered = sum(x[cols.index("unanswered")] for x in rows)
            return (
                f"The most common question is about {r['category'].replace('_', ' ')} ({r['inquiries']}). "
                f"{unanswered} questions never got a reply."
            )
        case "leads_to_follow_up":
            return f"{len(rows)} people asked to buy, got no reply and have not ordered since. Call them first."
        case "cross_channel_customers":
            return f"{len(rows)} customers buy through more than one channel. The top one is {r['name']}."
    return ""


CHARTS = {
    "revenue_by_channel": ("channel", "revenue", "$"),
    "unpaid": ("channel", "pending", "$"),
    "top_products": ("product", "revenue", "$"),
    "inquiry_topics": ("category", "inquiries", ""),
}


def render(answers, quality, meta):
    sections = []
    for a in answers:
        chart = ""
        if a["id"] in CHARTS:
            label, value, unit = CHARTS[a["id"]]
            rows = [dict(zip(a["columns"], r, strict=True)) for r in a["rows"]]
            chart = bars(rows, label, value, unit)
        sections.append(
            f'<section id="{a["id"]}"><h2>{escape(a["question"])}</h2>'
            f'<p class="answer">{escape(headline(a))}</p>{chart}'
            f"<details><summary>Rows ({len(a['rows'])})</summary>{table(a)}</details></section>"
        )
    dropped = "".join(f"<li>{escape(s)} {escape(i)}: {escape(r)}</li>" for s, i, r in quality["dropped"])
    fixed = ", ".join(f"{k}: {v}" for k, v in sorted(quality["fixed"].items()))
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Order inbox insights</title>
<style>
body{{font-family:system-ui,sans-serif;max-width:860px;margin:2rem auto;padding:0 1rem;color:#1d1d1b;line-height:1.5}}
h1{{margin-bottom:.2rem}} h2{{font-size:1.1rem;margin-top:2.2rem}} .meta{{color:#555;font-size:.9rem}}
.answer{{font-size:1.05rem;font-weight:600}} table{{border-collapse:collapse;font-size:.85rem;margin-top:.5rem}}
td,th{{border:1px solid #ddd;padding:.3rem .5rem;text-align:left;vertical-align:top}} svg text{{fill:#1d1d1b}}
</style></head><body>
<h1>Order inbox insights</h1>
<p class="meta">Sources: {escape(meta["mode"])}. Questions labeled by: {escape(meta["labels"])}.
Rows read: {escape(", ".join(f"{k} {v}" for k, v in quality["rows_in"].items()))}.</p>
{"".join(sections)}
<section id="quality"><h2>Data quality: what was fixed and what was left out</h2>
<p>Rewritten to one format: {escape(fixed) or "nothing"}. Duplicates merged: {len(quality["duplicates"])}.</p>
<ul>{dropped}</ul></section>
</body></html>
"""
