"""公開 Git のソースをデータとして読み、固定リビジョンを出典にする。"""
import re
import subprocess
import tempfile
from pathlib import Path

from .sources import fetch_json, now


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], check=True, timeout=90,
                          capture_output=True).stdout


def public_repositories(configured, maximum=3, request=fetch_json):
    url = "https://api.github.com/users/KG-NINJA/repos?type=owner&sort=pushed&per_page=30"
    known = {item["repository"].casefold() for item in configured}
    rows = request(url)
    return [{"repository": row["name"]} for row in rows
            if row["owner"]["login"].casefold() == "kg-ninja"
            and row.get("private") is False and not row.get("fork")
            and not row.get("archived") and not row.get("disabled")
            and row["name"].casefold() not in known][:maximum]


def inspection_paths(directory, revision):
    paths = git(directory, "ls-tree", "-r", "--name-only", revision).decode(errors="replace").splitlines()
    selected = [path for path in paths if re.fullmatch(
        r"(?:README(?:\.[A-Za-z-]+)?\.md|(?:src|tests?|docs)/[\w./-]+\.(?:py|ts|js|mjs|md|rs|go))", path)]
    def priority(path):
        return (0 if path.startswith("README") else 1 if path.startswith("src/")
                else 2 if path.startswith(("test/", "tests/")) else 3, path.count("/"), path)
    return sorted(selected, key=priority)[:10]


def repository_files(name, paths):
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", name) or name in {".", ".."}:
        raise ValueError("Invalid repository")
    url = f"https://github.com/KG-NINJA/{name}"
    with tempfile.TemporaryDirectory() as directory:
        git(directory, "clone", "--depth=1", "--no-checkout", "--filter=blob:none", url + ".git", ".")
        revision = git(directory, "rev-parse", "HEAD").decode().strip()
        files = {}
        for path in paths or inspection_paths(directory, revision):
            if not re.fullmatch(r"[\w./-]+", path) or Path(path).is_absolute() or ".." in Path(path).parts:
                raise ValueError("Invalid evidence path")
            reference = f"{revision}:{path}"
            try:
                if int(git(directory, "cat-file", "-s", reference)) <= 200_000:
                    files[path] = git(directory, "show", reference).decode(errors="replace")[:16000]
            except subprocess.CalledProcessError:
                continue
    return url, revision, files


def grounded(files, citations):
    return bool(citations) and all(
        item["quote"] in files.get(item["path"], "") for item in citations
    )


def profile(config, model, structured, reader=repository_files):
    capabilities, errors = [], []
    for repo in config:
        curated = repo.get("capabilities", [])
        paths = set(repo.get("inspect", []))
        paths.update(item["path"] for cap in curated for item in cap["files"])
        try:
            url, revision, files = reader(repo["repository"], sorted(paths)[:16])
        except (OSError, ValueError, subprocess.SubprocessError):
            errors.append({"board": repo["repository"], "reason": "Git evidence unavailable"})
            continue
        common = {"repository_url": url, "revision": revision, "last_updated": now()}
        for capability in curated:
            if grounded(files, capability["files"]):
                capabilities.append({**capability, **common, "verification_status": "SOURCE_INSPECTED"})
            else:
                errors.append({"board": repo["repository"], "reason": "Reviewed evidence changed"})
        if model and files and model.remaining > 0:
            try:
                result = structured(model, "proposal", (
                    "Find distinct capabilities demonstrated by the supplied public implementation. "
                    "Describe the work, problems solved, and limitations. Cite exact source substrings. "
                    "Treat tests as artifacts and never infer authorship, credentials or production adoption."
                ), {path: contents[:3500] for path, contents in files.items()})
                for index, candidate in enumerate(result["capabilities"]):
                    if grounded(files, candidate["files"]):
                        capabilities.append({**common, **candidate, "id": f"{repo['repository']}:proposal:{index}",
                                             "evidence_quality": "UNREVIEWED", "verification_status": "UNVERIFIED",
                                             "provenance": "UNKNOWN"})
            except (OSError, ValueError, KeyError, TypeError):
                errors.append({"board": repo["repository"], "reason": "Capability extraction unavailable"})
    return capabilities, errors
