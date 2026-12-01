"""ローカル CLI と静的ダッシュボード用のレポートを提供する。"""
import argparse
import itertools
import sys
from pathlib import Path

from .engine import (cached_assessment, eligibility, evaluate, read_json, shortlist, structured,
                     validator, write_json)
from .evidence import profile, public_repositories
from .model import Model
from .sources import discover, find_url, now

DEFAULT_CONFIG = Path(__file__).with_name("config.example.json")


def bounded(config, key, default, maximum):
    return max(1, min(maximum, int(config.get(key, default))))


def run(args):
    config = read_json(args.config)
    limits = config.get("limits", {})
    model = None if args.collect_only else Model(config["model"], bounded(limits, "calls", 35, 100),
                                                  args.allow_external)
    repos = config["repositories"][:12]
    evidence_errors = []
    if model and config.get("discover_public_repositories", True):
        try:
            repos = [*repos, *public_repositories(repos)][:12]
        except (OSError, ValueError, TypeError, KeyError):
            evidence_errors.append({"board": "KG-NINJA", "reason": "Public repository discovery unavailable"})
    if model:
        # 求人評価と埋め込みの予算を先に確保する。
        reserved = min(model.remaining, bounded(limits, "jobs", 12, 40) + bool(model.embedding))
        model.remaining -= reserved
    caps, refresh_errors = profile(repos, model, structured)
    evidence_errors.extend(refresh_errors)
    if model:
        model.remaining += reserved
    for cap in caps:
        validator("capability").validate(cap)
    evidence = {cap["id"]: cap for cap in caps if cap["verification_status"] == "SOURCE_INSPECTED"}
    jobs, errors = discover(config["boards"][:bounded(limits, "boards", 12, 24)])
    if args.url:
        jobs = find_url(jobs, args.url)
    report = {
        "generated_at": now(), "capabilities": caps, "jobs": [],
        "source_errors": evidence_errors + errors, "evaluation_failures": 0, "new_high_fit": [],
    }
    collected = jobs
    if args.collect_only:
        return report, collected
    if jobs and not evidence:
        raise ValueError("No verified capability evidence available")
    if jobs:
        groups = {}
        for job in jobs:
            groups.setdefault(job["source_url"], []).append(job)
        candidates = (job for row in itertools.zip_longest(*groups.values()) for job in row if job)
        jobs = shortlist(list(itertools.islice(candidates, bounded(limits, "candidates", 200, 240))), evidence,
                         model, bounded(limits, "jobs", 12, 40))
    for job in jobs:
        try:
            assessment = cached_assessment(model, job, evidence, args.cache)
            reviewed = config.get("reviewed_requirements", {})
            if args.public:
                _, compliance, employment, _ = eligibility(job, assessment, reviewed)
                if compliance == "UNMET" or employment == "INELIGIBLE":
                    continue
            report["jobs"].append(evaluate(job, assessment, evidence,
                                           {} if args.public else reviewed,
                                           {} if args.public else config.get("preferences", {})))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError):
            report["evaluation_failures"] += 1
    report["jobs"].sort(key=lambda job: (not job["recommended"], -job["scores"]["compatibility"], job["id"]))
    previous = read_json(args.output).get("jobs", []) if args.output.is_file() and not args.url else []
    threshold = bounded(limits, "high_fit", 70, 100)
    def high_fit(job):
        return job["recommended"] and job["scores"]["compatibility"] >= threshold
    prior = {job["id"] for job in previous if high_fit(job)}
    report["new_high_fit"] = [job["id"] for job in report["jobs"] if high_fit(job) and job["id"] not in prior]
    return report, collected


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=Path.home() / ".local/share/sjde/report.json")
    parser.add_argument("--cache", type=Path, default=Path.home() / ".cache/sjde")
    parser.add_argument("--url", help="Evaluate one official URL on a configured board")
    parser.add_argument("--collect-only", action="store_true", help="Verify source collection without using a model")
    parser.add_argument("--public", action="store_true", help="Exclude private preferences and decisions")
    parser.add_argument("--allow-external", action="store_true", help="Authorize external API calls")
    parser.add_argument("--serve", action="store_true", help="Serve the local dashboard")
    return parser.parse_args()


def main():
    args = arguments()
    if args.serve:
        from .server import serve

        serve(args)
        return 0
    try:
        report, jobs = run(args)
        validator("report").validate(report)
        write_json(args.output, report)
        print(f"Collected {len(jobs)} candidates; evaluated {len(report['jobs'])}; "
              f"{len(report['capabilities'])} capabilities; {report['evaluation_failures']} evaluation failures.")
        for error in report["source_errors"]:
            print(f"{error['board']}: {error['reason']}")
        return int(bool(report["evaluation_failures"] or (not jobs and report["source_errors"])
                        or (args.url and not jobs)))
    except KeyError:
        print("SJDE configuration or upstream response is missing a required field.", file=sys.stderr)
    except (OSError, ValueError, TypeError, IndexError) as error:
        print(f"SJDE could not finish ({type(error).__name__}). Check provider availability and configuration.",
              file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
