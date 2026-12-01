"""職務と公開実装を比較し、資格判定とランキングを計算する。"""
import hashlib
import json
import re
from pathlib import Path

from jsonschema import Draft202012Validator

from .model import cosine

SCHEMAS = Path(__file__).with_name("schemas")
WEIGHTS = {
    "DIRECT_MATCH": 1.0, "TRANSFERABLE_CAPABILITY": .75, "AI_ASSISTED_FEASIBLE": .6,
    "LEARNING_REQUIRED": .2, "HARD_REQUIREMENT_UNMET": 0, "INSUFFICIENT_EVIDENCE": 0,
}
POSITIVE = {"DIRECT_MATCH", "TRANSFERABLE_CAPABILITY", "AI_ASSISTED_FEASIBLE"}
INSTRUCTIONS = """Decompose the work in the listing into distinct daily responsibilities.
Use exact, contiguous verbatim quotes for every extracted item and every responsibility.
Separate prerequisites, preferred qualifications, languages, location and human interactions.
Include location restrictions and language fluency requirements in mandatory.
Include all explicitly mandatory credentials and years/specific experience in non_substitutable and mandatory.
Each mapping must cite relevant supplied evidence IDs only and discuss limitations.
DIRECT_MATCH means the demonstrated implementation performs comparable work.
TRANSFERABLE_CAPABILITY means a demonstrated method transfers with stated differences.
AI_ASSISTED_FEASIBLE requires a demonstrated AI-assisted workflow on analogous work.
Do not rely on AI ability alone or infer credentials from repository code.
If evidence is missing, use INSUFFICIENT_EVIDENCE. Use LEARNING_REQUIRED for a concrete gap.
For ai_policy, cite operational practices of the employer, including explicit tools or prohibitions.
Mentions of AI products or marketing do not demonstrate tool use by employees.
Flag unconventional opportunities from actual work, not a list of titles.
Use the listing's language for analysis and give concise employer questions and an application strategy.
Never invent links, authorship, credentials, performance or employment history."""


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def validator(name):
    return Draft202012Validator(read_json(SCHEMAS / f"{name}.json"))


def structured(model, name, instructions, data):
    check = validator(name)
    result = model.structured(instructions, data, check.schema)
    if not check.is_valid(result):
        raise ValueError("Invalid structured model output")
    return result


def grounded_assessment(result, job, evidence):
    for value in result.values():
        if isinstance(value, list):
            for item in value:
                if isinstance(item, dict) and "quote" in item:
                    if len(item["quote"].strip()) < 8 or item["quote"] not in job["description"]:
                        raise ValueError("Unverifiable listing citation")
    for task in result["tasks"]:
        ids = task["evidence_ids"]
        if any(key not in evidence for key in ids):
            raise ValueError("Unknown evidence ID")
        task["evidence_ids"] = list(dict.fromkeys(ids))
        if task["classification"] == "AI_ASSISTED_FEASIBLE":
            supported = any(evidence[key]["provenance"] == "AI_ASSISTED" for key in ids)
        else:
            supported = bool(ids)
        if task["classification"] in POSITIVE and not supported:
            task.update(classification="INSUFFICIENT_EVIDENCE", rationale="Supporting evidence is missing.")
    return result


def cached_assessment(model, job, evidence, directory):
    data = {"description": job["description"], "location": job["location"],
            "evidence": [{key: value for key, value in cap.items() if key != "last_updated"}
                         for cap in evidence.values()]}
    fingerprint = [model.provider, model.base, model.name, INSTRUCTIONS, validator("evaluation").schema, data]
    digest = hashlib.sha256(json.dumps(fingerprint, sort_keys=True).encode()).hexdigest()
    path = directory / f"{digest}.json"
    if path.is_file():
        result = read_json(path)
        if validator("evaluation").is_valid(result):
            return grounded_assessment(result, job, evidence)
    result = grounded_assessment(structured(model, "evaluation", INSTRUCTIONS, data), job, evidence)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    write_json(path, result)
    return result


def write_json(path, value):
    import os
    import tempfile

    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
        temp_path = Path(handle.name)
        try:
            json.dump(value, handle, ensure_ascii=False, allow_nan=False, indent=2)
            handle.write("\n")
            handle.close()
            os.replace(temp_path, path)
        finally:
            temp_path.unlink(missing_ok=True)


JAPAN_REMOTE = re.compile(
    r"\bremote (?:from|within|anywhere in) Japan\b|日本国内(?:から|で)(?:の)?リモート(?:勤務|ワーク)",
    re.I,
)
JAPAN_EXCLUDED = re.compile(
    r"\b(?:no remote work from Japan|remote work from Japan is not (?:allowed|permitted))\b"
    r"|日本(?:国内)?からのリモート勤務(?:は)?不可",
    re.I,
)


def eligibility(job, assessment, reviewed):
    # 審査済みの判断を掲載 ID と原文の組み合わせにだけ適用する。
    decisions = reviewed.get(job["id"], {})
    requirements = [{**item, "status": decisions.get(item["quote"], "UNKNOWN")}
                    for item in assessment["mandatory"]]
    known_quotes = {item["quote"] for item in requirements}
    for quote, status in decisions.items():
        if isinstance(quote, str) and len(quote.strip()) >= 8 and quote in job["description"] and quote not in known_quotes:
            requirements.append({"text": quote, "quote": quote, "kind": "other", "status": status})
    for item in requirements:
        if item["status"] not in {"MET", "UNMET"}:
            item["status"] = "UNKNOWN"
    statuses = {item["status"] for item in requirements}
    compliance = "UNMET" if "UNMET" in statuses else (
        "MET" if statuses == {"MET"} else "UNKNOWN")
    location = [item for item in requirements if item["kind"] in {"location", "work_authorization", "language"}]
    employment = "INELIGIBLE" if any(i["status"] == "UNMET" for i in location) else "UNKNOWN"
    if location and all(i["status"] == "MET" for i in location):
        employment = "REVIEWED_REQUIREMENTS_MET"
    # 現地勤務の要件や日本からの就労可否を求人の Remote 表示から推定しない。
    remote = "UNKNOWN"
    if job["workplace_type"].lower() in {"on-site", "onsite", "on site"} or JAPAN_EXCLUDED.search(job["description"]):
        remote = "NO"
    # 断定には地理的範囲が明記された肯定文と公式 Remote メタデータの両方が必要。
    elif job["workplace_type"].lower() == "remote" and any(
        JAPAN_REMOTE.match(item["quote"]) for item in assessment["location"]
    ):
        remote = "YES"
    return requirements, compliance, employment, remote


def ai_policy(items):
    practices = {item["practice"] for item in items}
    concrete = practices - {"prohibited", "marketing", "ai_product"}
    if "prohibited" in practices:
        return "RESTRICTED", 0
    if concrete.intersection({"coding_agents", "agentic_development"}) and len(concrete) >= 2:
        return "CONFIRMED_AI_NATIVE", 1
    if concrete:
        return "SUGGESTIVE", .7
    if "ai_product" in practices:
        return "CONVENTIONAL_AI_ROLE", .5
    if "marketing" in practices:
        return "AI_MARKETING_ONLY", .5
    return "UNKNOWN", .5


def preference_score(job, assessment, preferences, japan_remote):
    values = []
    for key, score in (
        ("remote", {"remote": 1, "hybrid": .5, "onsite": 0, "on-site": 0}.get(job["workplace_type"].lower())),
        ("direct_employment", 0 if job.get("staffing") is True else None),
        ("avoid_staffing", 0 if job.get("staffing") is True else None),
        ("international", 1 if job.get("international") is True else None),
        ("ai_native", ai_policy(assessment["ai_policy"])[1]),
        ("outcome_oriented", 1 if any(item["practice"] == "outcome_evaluation"
                                     for item in assessment["ai_policy"]) else None),
    ):
        if preferences.get(key):
            values.append(.5 if score is None else score)
    # 明示された時給と同一通貨だけを比較する。
    if preferences.get("country") == "Japan":
        values.append({"YES": 1, "NO": 0}.get(japan_remote, .5))
    languages = preferences.get("languages", [])
    requirement_text = " ".join(item["quote"] for item in assessment["languages"])
    if languages:
        mentions = {name for name, pattern in {
            "Japanese": r"\bJapanese\b|日本語", "English": r"\bEnglish\b|英語",
        }.items() if re.search(pattern, requirement_text, re.I)}
        values.append(.5 if not mentions else float(mentions.issubset(languages)))
    hourly = re.search(r"(?:JPY|¥|￥)\s*([\d,]+)\s*(?:/\s*(?:hour|hr|h)\b|per hour|/時)", job["compensation"], re.I)
    if preferences.get("min_jpy_hour"):
        values.append(.5 if not hourly else float(int(hourly[1].replace(",", "")) >= preferences["min_jpy_hour"]))
    return sum(values) / len(values) if values else .5


def evaluate(job, assessment, evidence, reviewed, preferences):
    requirements, compliance, employment, remote = eligibility(job, assessment, reviewed)
    policy, ai = ai_policy(assessment["ai_policy"])
    tasks = assessment["tasks"]
    for task in tasks:
        if any(item["status"] == "UNMET" and item["quote"] == task["quote"] for item in requirements):
            task.update(classification="HARD_REQUIREMENT_UNMET")
        elif policy == "RESTRICTED" and task["classification"] == "AI_ASSISTED_FEASIBLE":
            task.update(classification="INSUFFICIENT_EVIDENCE",
                        rationale="Feasibility requires an AI-assisted workflow and the listing restricts AI use.")
    fit = sum(WEIGHTS[task["classification"]] for task in tasks) / len(tasks)
    confidence = sum(max((1 if evidence[key]["evidence_quality"] == "SOURCE_AND_TESTS" else .65
                          for key in task["evidence_ids"]), default=0)
                     for task in tasks if task["classification"] in POSITIVE) / len(tasks)
    transfer_weights = {"DIRECT_MATCH": .8, "TRANSFERABLE_CAPABILITY": 1, "AI_ASSISTED_FEASIBLE": .65}
    transfer = sum(transfer_weights.get(task["classification"], 0) for task in tasks) / len(tasks)
    preference = preference_score(job, assessment, preferences, remote)
    score = 35 * fit + 25 * confidence + 20 * ai + 10 * transfer + 10 * preference
    return {
        **{key: value for key, value in job.items() if key != "description"},
        "assessment": assessment, "mandatory_requirements": requirements,
        "unmatched_responsibilities": [task for task in tasks if task["classification"] not in POSITIVE],
        "mandatory_compliance": compliance, "employment_eligibility": employment,
        "japan_remote_eligibility": remote, "ai_compatibility": policy,
        "scores": {"compatibility": round(score, 1), "capability": round(100 * fit, 1),
                   "evidence_confidence": round(100 * confidence, 1)},
        "recommended": (job["availability"] == "ACTIVE" and compliance != "UNMET"
                        and employment != "INELIGIBLE" and fit >= .6 and confidence >= .4),
        "discovery_reason": ("Documented transferable work outside conventional role categories."
                             if assessment["unconventional"] else "Responsibilities compared with public implementation evidence."),
    }


def shortlist(jobs, evidence, model, maximum):
    if not model.embedding or not evidence or len(jobs) <= maximum:
        return jobs[:maximum]
    capabilities = [" ".join([cap["description"], *cap["problems"], cap["implementation"]])
                    for cap in evidence.values()]
    vectors = model.embed(capabilities + [job["description"][:5000] for job in jobs])
    if len(vectors) != len(jobs) + len(capabilities):
        raise ValueError("Unexpected embedding count")
    references = vectors[:len(capabilities)]
    candidates = zip(jobs, vectors[len(capabilities):], strict=True)
    return [job for job, _ in sorted(candidates, key=lambda pair: -max(
        cosine(pair[1], reference) for reference in references))[:maximum]]
