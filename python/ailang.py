#!/usr/bin/env python3
"""ailang: best models per programming language.

Reads the AA-Omniscience net score per programming language from the
omniscience page of Artificial Analysis. Its api does not serve these
scores, and the page holds only the models it shows by default.

Per language, ailang prints the model with the best net score, and
that score. On a tie, the more intelligent model wins, then the
cheaper one. --pareto prints the model with the highest score per
cost to run the evaluation. That model is on the Pareto frontier of
score and cost. It uses only models with a known cost and a score
above 0 and within --minimum percent of the best score for that
language, 80 by default. It prints a dash when there is none.

The gap column shows how many percent the score is below the best
score for that language of all models in the config, whatever --type
is set to.

The effort column shows the effort level that the score is for, or a
dash if the page names no level. The page holds one level per model.

--type open uses only models with open weights. --type american,
chinese or european uses only models made by a company based there.
A creator that ORIGINS does not list matches none of these.

Only models in ~/.aimap.toml are used, matched by the name that the
artificial-analysis evaluator knows them by, as in aimap. The page is
cached in ~/.cache/aimap for 24 hours; --update fetches it again.

Usage:
  ailang.py [-t TYPE] [-p] [-m 80] [-f FILE] [-u]
"""

import argparse
import json
import math
import re
import sys
import tomllib
import urllib.error
import urllib.request

from aimap import (
    CACHE_TTL,
    CONFIG,
    USER_AGENT,
    cache_read,
    cache_write,
    load_config,
    number,
    rated_name,
    squash,
    warn,
)

PAGE = "https://artificialanalysis.ai/evaluations/omniscience"
TIMEOUT = 20
# Where the creators on the page are based, by their slug there.
ORIGINS = {
    "alibaba": "chinese",
    "anthropic": "american",
    "aws": "american",
    "deepseek": "chinese",
    "google": "american",
    "inclusionai": "chinese",
    "kimi": "chinese",
    "meta": "american",
    "minimax": "chinese",
    "mistral": "european",
    "nvidia": "american",
    "openai": "american",
    "reflection": "american",
    "tencent": "chinese",
    "thinking-machines": "american",
    "xai": "american",
    "zai": "chinese",
}
TYPES = ["open", *sorted(set(ORIGINS.values()))]
# Columns that hold numbers, which are right aligned.
NUMBERS = ("score", "gap")
# Next.js streams the page data as strings passed to this call.
CHUNK = re.compile(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)')
MODELS_KEY = '"initialModels":'


def fetch_page():
    """The models the omniscience page holds, and an error if any."""
    req = urllib.request.Request(PAGE, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            html = resp.read().decode()
        flight = "".join(json.loads(f'"{c}"') for c in CHUNK.findall(html))
        start = flight.find(MODELS_KEY)
        if start < 0:
            return None, "no model data in page"
        models, _ = json.JSONDecoder().raw_decode(flight, start + len(MODELS_KEY))
    except (urllib.error.URLError, OSError, ValueError) as e:
        return None, str(e)[:120]
    if not isinstance(models, list):
        return None, "unexpected model data"
    return [m for m in models if isinstance(m, dict)], None


def page_models(max_age):
    """Cached page models, else fetched and cached."""
    models = cache_read("omniscience", max_age)
    if isinstance(models, list):
        return models
    models, err = fetch_page()
    if err:
        warn(f"omniscience: {err}")
        return []
    cache_write("omniscience", models)
    return models


def of_type(model, kind):
    """True when a page model is of this type, or no type is given."""
    if kind is None:
        return True
    if kind == "open":
        return model.get("isOpenWeights") is True
    creator = model.get("creator")
    return isinstance(creator, dict) and ORIGINS.get(creator.get("slug")) == kind


def entries(page, models, rater, kind):
    """Name, intelligence, cost, effort and language scores per model."""
    by_slug = {
        squash(m["slug"]): m
        for m in page
        if isinstance(m.get("slug"), str) and of_type(m, kind)
    }
    chosen = [
        (str(m.get("name", "")), by_slug[slug])
        for m in models
        if (slug := rated_name(m, rater)) in by_slug
    ]
    found = []
    for name, m in chosen:
        scores = m.get("scoreBySweLanguage")
        if not isinstance(scores, dict):
            continue
        scores = {k: s for k, v in scores.items() if (s := number(v)) is not None}
        spent = m.get("evalCost")
        cost = number(spent.get("total")) if isinstance(spent, dict) else None
        intelligence = number(m.get("intelligenceIndex"))
        effort = m.get("effort")
        effort = effort.get("slug") if isinstance(effort, dict) else None
        # A zero cost means the page does not know it.
        found.append((name, intelligence, cost or None, effort, scores))
    return found


def rate(found, lang):
    """Name, score, intelligence, cost and effort of models with a score."""
    return [
        (n, s[lang], -math.inf if i is None else i, c or math.inf, e)
        for n, i, c, e, s in found
        if lang in s
    ]


def best(rated):
    """Model with the best score, then intelligence, then lowest cost."""
    return max(rated, key=lambda r: (r[1], r[2], -r[3]), default=None)


def best_value(rated, top, minimum):
    """Model with the best score per cost, close enough to the top."""
    # Score per cost means nothing for a score of 0 or less.
    bar = top[1] * minimum / 100
    rated = [r for r in rated if r[1] > 0 and r[1] >= bar and r[3] < math.inf]
    return max(rated, key=lambda r: (r[1] / r[3], r[1], r[2]), default=None)


def parse_args(argv):
    ap = argparse.ArgumentParser(
        description="Show the best models per programming language."
    )
    ap.add_argument(
        "-t",
        "--type",
        choices=TYPES,
        help="use only models with open weights, or made in this region",
    )
    ap.add_argument(
        "-p",
        "--pareto",
        action="store_true",
        help="show the model with the best score per cost",
    )
    ap.add_argument(
        "-m",
        "--minimum",
        type=float,
        default=80,
        metavar="PERCENT",
        help="with -p, use only models within this percentage of the best "
        "score, default: 80",
    )
    ap.add_argument(
        "-f", "--file", default=CONFIG, help=f"config file, default: {CONFIG}"
    )
    ap.add_argument("-u", "--update", action="store_true", help="fetch the page again")
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    try:
        cfg = load_config(args.file)
    except OSError as e:
        print(f"error: cannot read {args.file}: {e}", file=sys.stderr)
        return 2
    except tomllib.TOMLDecodeError as e:
        print(f"error: bad TOML in {args.file}: {e}", file=sys.stderr)
        return 2
    evaluators = [e for e in cfg.get("model_evaluators", []) if isinstance(e, dict)]
    rater = next(
        (
            str(e.get("name"))
            for e in evaluators
            if str(e.get("type") or "artificial-analysis") == "artificial-analysis"
        ),
        "artificial-analysis",
    )
    models = [m for m in cfg.get("models", []) if isinstance(m, dict)]

    page = page_models(0 if args.update else CACHE_TTL)
    found = entries(page, models, rater, args.type)
    everyone = entries(page, models, rater, None)
    if not found:
        warn("no models with language scores")
        return 1
    languages = sorted({lang for *_, scores in found for lang in scores}, key=str.lower)
    rows = []
    for lang in languages:
        rated = rate(found, lang)
        top = best(rated)
        pick = best_value(rated, top, args.minimum) if args.pareto else top
        # The gap is to the best of all models, whatever the type.
        peak = best(rate(everyone, lang))[1]
        row = [lang, "-", "-", "-", "-"]
        if pick:
            gap = f"{pick[1] / peak - 1:.0%}" if peak > 0 else "-"
            row = [lang, pick[0], f"{pick[1]:.1f}", pick[4] or "-", gap]
        rows.append(row)

    header = ["language", "model", "score", "effort", "gap"]
    widths = [max(map(len, column)) for column in zip(header, *rows)]
    for line in [header, ["-" * w for w in widths], *rows]:
        cells = zip(line, widths, header)
        text = [t.rjust(w) if h in NUMBERS else t.ljust(w) for t, w, h in cells]
        print("  ".join(text).rstrip())
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BrokenPipeError:
        sys.exit(0)
