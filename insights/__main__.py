"""Run the pipeline:  python -m insights [--live] [--claude] [--out out]

Default is fully offline (fixtures + keyword rules), which is what CI runs.
--live reads Shopify, Airtable and the Google Sheet. --claude labels questions with the Claude API.
"""

import argparse
import json
import os
from dataclasses import asdict
from pathlib import Path

from . import classify, normalize, questions, sources, store
from .dashboard import render


def load_dotenv(path=".env"):
    """Minimal .env reader so the project has no dependencies. Never prints values."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            if value.strip():
                os.environ.setdefault(key.strip(), value.strip())


def run(live=False, use_claude=False, out="out", opener=None):
    kwargs = {"opener": opener} if opener else {}
    quality = normalize.Quality()
    orders = normalize.from_shopify(sources.shopify(live, **kwargs), quality)
    orders += normalize.from_sheet(sources.sheet(live, **kwargs), quality)
    inquiries = normalize.from_airtable(sources.airtable(live, **kwargs), quality)
    labels, report = classify.classify_all(inquiries, use_claude, **kwargs)

    out = Path(out)
    out.mkdir(exist_ok=True)
    db_path = out / "insights.db"
    db_path.unlink(missing_ok=True)
    db = store.load(orders, inquiries, labels, str(db_path))
    answers = questions.answer_all(db)
    db.close()

    q = asdict(quality)
    meta = {
        "mode": "live APIs" if live else "offline fixtures",
        "labels": f"{report['backend']} ({report['fallbacks']} fallbacks to rules)",
    }
    (out / "answers.json").write_text(
        json.dumps({"meta": meta, "quality": q, "answers": answers}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out / "dashboard.html").write_text(render(answers, q, meta), encoding="utf-8")
    return answers, q, meta


def main():
    parser = argparse.ArgumentParser(prog="python -m insights", description=__doc__.splitlines()[0])
    parser.add_argument("--live", action="store_true", help="read the real APIs (settings in .env)")
    parser.add_argument("--claude", action="store_true", help="label questions with the Claude API")
    parser.add_argument("--out", default="out")
    args = parser.parse_args()
    load_dotenv()
    answers, quality, meta = run(args.live, args.claude, args.out)
    from .dashboard import headline

    for a in answers:
        print(f"- {a['question']}\n  {headline(a)}")
    print(
        f"\nDropped {len(quality['dropped'])} rows, merged {len(quality['duplicates'])} duplicates. "
        f"Labels: {meta['labels']}.\nDashboard: {Path(args.out) / 'dashboard.html'}"
    )


if __name__ == "__main__":
    main()
