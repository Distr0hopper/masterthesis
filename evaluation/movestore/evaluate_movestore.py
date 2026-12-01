#!/usr/bin/env python3
"""Evaluate the MoveApps CWL packager against every repository of the movestore organisation.

For each repository of https://github.com/movestore the script determines how far it gets:

  1. discover   list all repositories of the organisation (GitHub REST API)
  2. classify   decide from the files in the repository what it is; only R function apps
                (appspec.json-based apps with an RFunction.R) are in scope of the packager,
                templates, Shiny apps, Python apps and repositories without an app are excluded,
                and so are archived repositories and forks (see in_scope)
  3. package    generate the CWL CommandLineTool with the packager (package_repo)
  4. build      build the per-app Docker image from the dockerFile embedded in the CWL
  5. run        execute the CWL with cwltool on a test dataset (move2 object), every setting
                at its appspec.json default; the run succeeds when cwltool exits with 0,
                which requires the app to have written output.rds

Apps with a file setting (USER_FILE/LOCAL_FILE) run like every other app, but without the
file: the packager cannot pass one in yet, so they are marked and reported separately.

Every app ends in exactly one status, so the counts form a funnel. Results are appended to
results.jsonl as they come in (an interrupted run continues with --resume) and summarised in
results.csv and summary.md: funnel, times per stage, and every failure with a cause that fixed
rules (CAUSE_RULES) derive from its error. The run environment is kept in environment.json, so
--report-only recomputes both reports from a finished run, and --compare lists what differs
from another run.

Requirements: the packager installed (pip install -e . in automated-packaging/), Docker,
cwltool, and a GitHub token in GITHUB_TOKEN (packaging makes ~5 API calls per app,
unauthenticated GitHub allows 60/h). Run it with the packager's Python, from the repo root:

Usage:
    automated-packaging/.venv/bin/python evaluation/movestore/evaluate_movestore.py
    ... evaluate_movestore.py --only RemoveOutliers --only Geofence
    ... evaluate_movestore.py --resume --jobs 2
    ... evaluate_movestore.py --report-only --out evaluation/movestore/results
    ... evaluate_movestore.py --report-only --compare other-run/results.jsonl
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import statistics
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import requests
import yaml
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from moveapps_cwl_packager.packager import (
    DEFAULT_IMAGE,
    GitHubUnavailableError,
    PackagingError,
    package_repo,
)

#: the packager under evaluation - its commit goes into environment.json, its test data is the input
PACKAGER_DIR = Path(__file__).resolve().parents[2] / "automated-packaging"

ORG = "movestore"
API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"

# classification of a repository, decided by the files at the root of its default branch
TEMPLATE = "template"
R_FUNCTION_APP = "r_function_app"
R_SHINY_APP = "r_shiny_app"
PYTHON_APP = "python_app"
NO_APP = "no_app"

# settings whose value is a file the user uploads on MoveApps; the packager maps them to a
# string, so the file cannot be passed in yet - apps with one are reported separately
FILE_SETTING_TYPES = {"USER_FILE", "LOCAL_FILE"}

# final status of an app; the order is the funnel
STATUSES = [
    "excluded",
    "package_failed",
    "build_failed",
    "build_timeout",
    "run_failed",
    "run_timeout",
    "success",
]


@dataclass
class Result:
    repo: str
    url: str
    category: str
    archived: bool
    fork: bool
    status: str = "excluded"
    commit_sha: str = ""
    settings: int = 0
    settings_without_default: int = 0
    file_settings: str = ""  # "id (TYPE)" of every FILE_SETTING_TYPES setting, comma-separated
    package_seconds: float = 0.0
    build_seconds: float = 0.0
    run_seconds: float = 0.0
    error: str = ""
    cause: str = ""  # derived from status and error by CAUSE_RULES when the reports are written
    finished_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


@dataclass(frozen=True)
class CauseRule:
    """A failure has this cause when its status is one of statuses and pattern is found in its
    error (or, with on_repo, in the repository name) and, if given, when holds for the result."""

    statuses: frozenset[str]
    pattern: str
    cause: str
    when: Callable[[dict], bool] | None = None
    on_repo: bool = False


PACKAGE, BUILD, RUN = frozenset({"package_failed"}), frozenset({"build_failed"}), frozenset({"run_failed"})

# The first matching rule gives the cause, so the specific rules come before the general ones.
# Only what the error itself shows: whether an R package is still on CRAN, for example, is not
# decided here. A failure no rule matches gets "other".
CAUSE_RULES = [
    CauseRule(PACKAGE, r"not a valid MoveApps R app: (Expecting|Invalid|Extra data|Unterminated)",
              "appspec.json is not valid JSON"),
    CauseRule(PACKAGE, r"providedAppFiles .* not in the repository",
              "providedAppFiles names a path that is not in the repository"),
    CauseRule(BUILD, r"R packages could not be installed",
              "an R package the app declares cannot be installed"),
    CauseRule(RUN, r"Error in source\(.*RFunction\.R", "RFunction.R does not parse"),
    CauseRule(RUN, r'inherited method .*"move2"|applied to an object of class "move2"',
              "calls the move (moveStack) API on the move2 input"),
    CauseRule(RUN, r"there is no package called",
              "loads an R package that is not installed (not declared in appspec.json)"),
    CauseRule(RUN, r'could not find function "getAppFilePath"',
              "calls getAppFilePath(), which the moveapps SDK of the image does not export"),
    CauseRule(RUN, r"without internet|Could not resolve host", "needs internet access"),
    CauseRule(RUN, r"movebankLogin", "needs Movebank credentials"),
    CauseRule(RUN, r"Please select an option|argument is of length zero|is not character or numeric",
              "a setting without default is null", when=lambda r: r["settings_without_default"] > 0),
    CauseRule(RUN, r".", "file setting: no file passed in", when=lambda r: bool(r.get("file_settings"))),
    CauseRule(RUN, r"object 'rFunction' not found", "RFunction.R defines no rFunction"),
    # appspec.json does not declare the input type (MoveApps keeps it with the app's registration),
    # so this rule goes by the repository name and comes after every rule on the error
    CauseRule(RUN, r"(?i)ctmm|telemetry", "probably expects a ctmm telemetry object (by repository name)",
              on_repo=True),
    CauseRule(frozenset({"build_timeout", "run_timeout"}), r"", "timeout"),
]


def in_scope(result: dict) -> bool:
    """An R function app that is neither archived nor a fork. Archiving hides a repository on
    purpose - it is most likely no longer maintained - and a fork repeats an app that is
    counted already (or one from outside the organisation)."""
    return result["category"] == R_FUNCTION_APP and not result["archived"] and not result["fork"]


def failure_cause(result: dict) -> str:
    if not in_scope(result) or result["status"] == "success":
        return ""
    for rule in CAUSE_RULES:
        text = result["repo"] if rule.on_repo else result["error"]
        if (result["status"] in rule.statuses and re.search(rule.pattern, text)
                and (rule.when is None or rule.when(result))):
            return rule.cause
    return "other"


# ---------------------------------------------------------------------------
# 1 + 2: discover and classify
# ---------------------------------------------------------------------------


def github_session(token: str | None) -> requests.Session:
    session = requests.Session()
    # a dropped connection or a 5xx from GitHub is retried instead of ending up in the results
    retry = Retry(total=5, backoff_factor=2, status_forcelist=(500, 502, 503, 504))
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.headers["Accept"] = "application/vnd.github+json"
    if token:
        session.headers["Authorization"] = f"Bearer {token}"
    return session


def list_repositories(session: requests.Session) -> list[dict]:
    repos, page = [], 1
    while True:
        resp = session.get(
            f"{API}/orgs/{ORG}/repos",
            params={"type": "all", "per_page": 100, "page": page},
            timeout=30,
        )
        resp.raise_for_status()
        batch = resp.json()
        if not batch:
            return sorted(repos, key=lambda r: r["name"].lower())
        repos += batch
        page += 1


def file_exists(session: requests.Session, repo: dict, path: str) -> bool:
    # raw.githubusercontent.com does not count against the API rate limit
    url = f"{RAW}/{ORG}/{repo['name']}/{repo['default_branch']}/{path}"
    return session.head(url, timeout=30, allow_redirects=True).status_code == 200


def classify(session: requests.Session, repo: dict) -> str:
    if repo["is_template"]:
        return TEMPLATE
    if file_exists(session, repo, "RFunction.R"):
        return R_FUNCTION_APP
    if file_exists(session, repo, "ShinyModule.R"):
        return R_SHINY_APP
    if file_exists(session, repo, "app/app.py"):
        return PYTHON_APP
    return NO_APP


# ---------------------------------------------------------------------------
# 3 - 5: package, build, run
# ---------------------------------------------------------------------------


def tail(text: str, lines: int = 15, chars: int = 1500) -> str:
    relevant = [line for line in text.strip().splitlines() if line.strip()]
    return "\n".join(relevant[-lines:])[-chars:]


def run_logged(cmd: list[str], log: Path, timeout: int, stdin: str | None = None) -> int:
    """Runs cmd with stdout+stderr written to log; raises TimeoutExpired."""
    with log.open("w") as fh:
        proc = subprocess.run(
            cmd, input=stdin, stdout=fh, stderr=subprocess.STDOUT, text=True, timeout=timeout
        )
    return proc.returncode


def is_r_error(line: str) -> bool:
    # R prints "Error in <call> : ..." or "Error: ..."; cwltool's own "Error collecting output" is no R error
    return line.startswith(("Error in ", "Error: "))


def run_error(app_dir: Path, run_log: Path) -> str:
    """The R error: from error.log if the SDK wrote one (in the kept job dir), else the last
    R error in the cwltool log (e.g. a library() call failing before the SDK took over),
    else the end of the cwltool log."""
    for error_log in app_dir.glob("tmp/**/error.log"):
        text = error_log.read_text(errors="replace")
        if text.strip():
            return tail(text)
    log_lines = run_log.read_text(errors="replace").splitlines()
    r_errors = [i for i, line in enumerate(log_lines) if is_r_error(line)]
    if r_errors:
        return tail("\n".join(log_lines[r_errors[-1]:r_errors[-1] + 3]))
    # cwltool failed on a JavaScript expression of the generated CWL before the container started
    js_errors = [line for line in log_lines if line.startswith("SyntaxError")]
    if js_errors:
        return f"Error: CWL expression failed - {js_errors[0]}"
    return tail("\n".join(log_lines))


def build_error(build_log: Path) -> str:
    """The packager's own message naming the R packages that could not be installed, else the
    end of the docker build log."""
    text = build_log.read_text(errors="replace")
    # the R output line, not the echoed RUN command that contains the same words
    missing = re.findall(r"R packages could not be installed: ([\w.]+(?:, [\w.]+)*)\s*$", text, re.MULTILINE)
    if missing:
        return f"Error: R packages could not be installed: {missing[-1]}"
    return tail(text)


def package_with_retry(args: argparse.Namespace, url: str, attempts: int = 4):
    """package_repo, retried when GitHub is unreachable: that is no property of the app, so
    after the last attempt the error propagates and the app is left for --resume."""
    for attempt in range(1, attempts + 1):
        try:
            return package_repo(url, args.default_image, args.github_token)
        except GitHubUnavailableError:
            if attempt == attempts:
                raise
            time.sleep(15 * attempt)


def evaluate_app(result: Result, args: argparse.Namespace) -> Result:
    app_dir = args.out / "apps" / result.repo
    shutil.rmtree(app_dir, ignore_errors=True)
    app_dir.mkdir(parents=True)

    # 3. package
    start = time.monotonic()
    try:
        packaged = package_with_retry(args, result.url)
    except GitHubUnavailableError:
        raise
    except PackagingError as exc:
        result.status, result.error = "package_failed", f"{type(exc).__name__}: {exc}"
        return result
    finally:
        result.package_seconds = round(time.monotonic() - start, 1)

    result.commit_sha = packaged.commit_sha
    result.settings = len(packaged.settings)
    result.settings_without_default = sum(
        1 for s in packaged.settings if s.get("defaultValue") in (None, "")
    )
    result.file_settings = ", ".join(
        f"{s['id']} ({s['type']})"
        for s in packaged.settings
        if str(s.get("type", "")).upper() in FILE_SETTING_TYPES
    )
    cwl_path = app_dir / f"{result.repo}.cwl"
    cwl_path.write_text(packaged.cwl)
    # only the input file: every setting falls back to its CWL default (the appspec.json
    # defaultValue), a setting without one stays null - exactly the generated inputs.yaml
    job_path = app_dir / "job.yaml"
    job_path.write_text(yaml.safe_dump({"input_rds": {"class": "File", "path": str(args.input)}}))

    # 4. build - cwltool would build the image itself; building it beforehand separates
    # build failures (e.g. an R package that no longer installs) from failures of the app
    docker = yaml.safe_load(packaged.cwl)["requirements"]["DockerRequirement"]
    image = docker["dockerImageId"]
    start = time.monotonic()
    try:
        code = run_logged(
            ["docker", "build", "--platform", "linux/amd64", "--tag", image,
             *(["--no-cache"] if args.no_cache else []), "-"],
            app_dir / "build.log",
            args.build_timeout,
            stdin=docker["dockerFile"],
        )
    except subprocess.TimeoutExpired:
        result.status = "build_timeout"
        return result
    finally:
        result.build_seconds = round(time.monotonic() - start, 1)
    if code != 0:
        # BuildKit could not fetch a file the Dockerfile ADDs (e.g. a 429 from
        # raw.githubusercontent.com): that is no property of the app, so it is left for --resume
        fetch_failed = re.search(r"ERROR: .*invalid response status \d+", (app_dir / "build.log").read_text(errors="replace"))
        if fetch_failed:
            raise RuntimeError(f"docker build could not fetch a file: {fetch_failed.group(0)}")
        result.status = "build_failed"
        result.error = build_error(app_dir / "build.log")
        return result

    # 5. run
    run_log = app_dir / "run.log"
    start = time.monotonic()
    try:
        code = run_logged(
            [
                args.cwltool,
                "--outdir", str(app_dir / "out"),
                "--tmpdir-prefix", f"{app_dir}/tmp/",
                "--tmp-outdir-prefix", f"{app_dir}/tmp/",
                "--leave-tmpdir",  # keeps error.log of a failed run
                str(cwl_path),
                str(job_path),
            ],
            run_log,
            args.run_timeout,
        )
    except subprocess.TimeoutExpired:
        result.status = "run_timeout"
        return result
    finally:
        result.run_seconds = round(time.monotonic() - start, 1)
        if not args.keep_images:
            subprocess.run(["docker", "rmi", "--force", image], capture_output=True)

    if code == 0 and (app_dir / "out" / "output.rds").exists():
        result.status = "success"
        shutil.rmtree(app_dir / "tmp", ignore_errors=True)
    else:
        result.status = "run_failed"
        result.error = run_error(app_dir, run_log)
    return result


# ---------------------------------------------------------------------------
# reporting
# ---------------------------------------------------------------------------


def load_results(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    rows = (json.loads(line) for line in path.read_text().splitlines() if line.strip())
    return {row["repo"]: row for row in rows}


def run_environment(args: argparse.Namespace) -> dict[str, str]:
    """What the numbers depend on besides the apps: the packager's commit (marked dirty when
    its sources differ from it), the default image, cwltool and Docker."""
    package_dir = PACKAGER_DIR

    def output(cmd: list[str]) -> str:
        try:
            return subprocess.run(cmd, capture_output=True, text=True, cwd=package_dir).stdout.strip()
        except OSError:
            return "unknown"

    commit = output(["git", "rev-parse", "--short", "HEAD"])
    if output(["git", "status", "--porcelain", "--", "moveapps_cwl_packager"]):
        commit += " (dirty)"
    return {
        "packager commit": commit,
        "default image": args.default_image,
        "cwltool": output([args.cwltool, "--version"]).split(" ")[-1],
        "docker": output(["docker", "version", "--format", "{{.Server.Version}}"]),
        "build platform": "linux/amd64",
        "build cache": "off" if args.no_cache else "on",
        "test input": args.input.name,
        "timeouts": f"build {args.build_timeout} s, run {args.run_timeout} s",
        "jobs": str(args.jobs),
    }


def time_rows(apps: list[dict]) -> list[str]:
    """Seconds per stage over the apps that reached it, and once over the successful apps."""
    rows = []
    for label, key, subset in (
        ("package", "package_seconds", apps),
        ("build", "build_seconds", apps),
        ("run", "run_seconds", apps),
        ("run, successful apps", "run_seconds", [r for r in apps if r["status"] == "success"]),
    ):
        values = sorted(r[key] for r in subset if r[key] > 0)
        if len(values) < 2:
            continue
        p25, _, p75 = statistics.quantiles(values, n=4, method="inclusive")
        rows.append(
            f"| {label} | {len(values)} | {statistics.median(values):.1f} | {p25:.1f} | "
            f"{p75:.1f} | {values[-1]:.1f} | {sum(values) / 60:.1f} |"
        )
    return rows


def code(text: str) -> str:
    """Markdown code span that survives backticks in R errors such as `map()`."""
    return f"`` {text} ``" if text else ""


def first_error_line(result: dict) -> str:
    error_lines = result["error"].splitlines() or [""]
    r_errors = [line for line in error_lines if is_r_error(line)]
    return (r_errors or error_lines)[-1][:200]


def write_reports(out: Path, results: list[dict], environment: dict[str, str]) -> str:
    results = sorted(results, key=lambda r: r["repo"].lower())
    for r in results:
        # a run from before in_scope evaluated archived apps and forks too - they count as
        # excluded all the same, their recorded result stays in results.jsonl
        if not in_scope(r):
            r["status"] = "excluded"
        r["cause"] = failure_cause(r)
    with (out / "results.csv").open("w", newline="") as fh:
        # lineterminator: csv ends rows with \r\n by default, the repository uses \n
        writer = csv.DictWriter(fh, fieldnames=list(Result.__dataclass_fields__), extrasaction="ignore",
                                lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)

    apps = [r for r in results if in_scope(r)]
    n_apps = len(apps)
    r_apps = [r for r in results if r["category"] == R_FUNCTION_APP]
    archived_apps = sum(1 for r in r_apps if r["archived"])
    forked_apps = sum(1 for r in r_apps if r["fork"] and not r["archived"])

    def count(predicate) -> int:
        return sum(1 for r in apps if predicate(r))

    def pct(n: int) -> str:
        return f"{100 * n / n_apps:.1f} %" if n_apps else "-"

    packaged = count(lambda r: r["status"] != "package_failed")
    built = count(lambda r: r["status"] in ("run_failed", "run_timeout", "success"))
    ran = count(lambda r: r["status"] == "success")

    # when the run ended, not when this report was written - --report-only gives the same file
    ended = max((datetime.fromisoformat(r["finished_at"]) for r in results), default=datetime.now(timezone.utc))
    lines = [
        f"# Evaluation of the MoveApps CWL packager on github.com/{ORG}",
        "",
        f"- date: {ended.astimezone(timezone.utc):%Y-%m-%d %H:%M} UTC",
        *(f"- {key}: `{value}`" for key, value in environment.items()),
        "",
        "## Repositories",
        "",
        "| Category | Repositories | of which archived | of which forks |",
        "| --- | ---: | ---: | ---: |",
    ]
    for category in (R_FUNCTION_APP, R_SHINY_APP, PYTHON_APP, TEMPLATE, NO_APP):
        rows = [r for r in results if r["category"] == category]
        lines.append(
            f"| {category} | {len(rows)} | {sum(r['archived'] for r in rows)} | "
            f"{sum(r['fork'] for r in rows)} |"
        )
    lines += [
        f"| **total** | **{len(results)}** | | |",
        "",
        "## Funnel (R function apps)",
        "",
        f"Of the {len(r_apps)} R function apps, archived repositories ({archived_apps}) and forks "
        f"({forked_apps}, not archived) are out of scope.",
        "",
        "| Stage | Apps | Share |",
        "| --- | ---: | ---: |",
        f"| in scope | {n_apps} | {pct(n_apps)} |",
        f"| packaged (CWL generated) | {packaged} | {pct(packaged)} |",
        f"| image built | {built} | {pct(built)} |",
        f"| ran successfully | {ran} | {pct(ran)} |",
        "",
        "## Final status",
        "",
        "A file for a USER_FILE/LOCAL_FILE setting cannot be passed in: these apps run without",
        "one (null, as without an upload); only files the repository bundles through",
        "appspec.json providedAppFiles are in the image.",
        "",
        "| Status | Apps | with file settings | with a setting without default |",
        "| --- | ---: | ---: | ---: |",
    ]
    for status in STATUSES[1:]:
        rows = [r for r in apps if r["status"] == status]
        with_files = sum(1 for r in rows if r.get("file_settings"))
        without_default = sum(1 for r in rows if r["settings_without_default"] > 0)
        lines.append(f"| {status} | {len(rows)} | {with_files} | {without_default} |")
    lines += [
        "",
        "## Times",
        "",
        "Seconds per stage over the R function apps that reached it (a failed stage counts too).",
        "",
        "| Stage | n | Median | P25 | P75 | Max | Total (min) |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        *time_rows(apps),
        "",
        "## Failures by cause",
        "",
        "The cause follows from the error by the rules in CAUSE_RULES of evaluate_movestore.py.",
        "",
        "| Status | Cause | Apps | Repositories |",
        "| --- | --- | ---: | --- |",
    ]
    failed = [r for r in apps if r["status"] != "success"]
    causes = {(r["status"], r["cause"]): None for r in failed}  # order of CAUSE_RULES below
    order = {rule.cause: i for i, rule in enumerate(CAUSE_RULES)}
    for status, cause in sorted(causes, key=lambda k: (STATUSES.index(k[0]), order.get(k[1], len(order)))):
        repos = [r["repo"] for r in failed if (r["status"], r["cause"]) == (status, cause)]
        lines.append(f"| {status} | {cause} | {len(repos)} | {', '.join(repos)} |")
    lines += ["", "## Failures", ""]
    for r in failed:
        files = f" [file settings: {r['file_settings']}]" if r.get("file_settings") else ""
        lines.append(f"- **{r['repo']}** ({r['status']}, {r['cause']}){files}: {code(first_error_line(r))}")

    summary = "\n".join(lines) + "\n"
    (out / "summary.md").write_text(summary)
    return summary


def write_comparison(out: Path, results: dict[str, dict], other_path: Path) -> str:
    """Every repository whose category, commit, status or R error differs from the other run."""
    other = load_results(other_path)
    fields = ("category", "commit_sha", "status")
    differences, differing = [], set()
    for repo in sorted(set(results) | set(other), key=str.lower):
        this, that = results.get(repo), other.get(repo)
        if this is None or that is None:
            differences.append(f"| {repo} | only in {'this' if that is None else 'the other'} run | | |")
            continue
        rows = [f"| {repo} | {name} | {code(that[name])} | {code(this[name])} |" for name in fields if this[name] != that[name]]
        if this["status"] == that["status"] != "success" and first_error_line(this) != first_error_line(that):
            rows.append(f"| {repo} | error | {code(first_error_line(that))} | {code(first_error_line(this))} |")
        if rows:
            differences += rows
            differing.add(repo)
    in_both = set(results) & set(other)
    lines = [
        f"# Comparison with {other_path}",
        "",
        f"- repositories: {len(results)} in this run, {len(other)} in the other, {len(in_both)} in both",
        f"- of those in both, same category, commit, status and R error: {len(in_both - differing)}",
        "",
        *(["| Repository | Differs in | Other run | This run |", "| --- | --- | --- | --- |", *differences]
          if differences else ["No differences."]),
    ]
    report = "\n".join(lines) + "\n"
    (out / f"comparison-{other_path.parent.name}.md").write_text(report)
    return report


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--input", type=Path, default=PACKAGER_DIR / "input-files" / "input1.rds",
                        help="test dataset passed as input_rds (default: automated-packaging/input-files/input1.rds)")
    parser.add_argument("--out", type=Path, default=here / "output",
                        help="directory for logs and reports (default: evaluation/movestore/output)")
    parser.add_argument("--only", action="append", metavar="REPO",
                        help="evaluate only this repository (repeatable)")
    parser.add_argument("--resume", action="store_true",
                        help="skip repositories already in results.jsonl")
    parser.add_argument("--jobs", type=int, default=1, help="apps evaluated in parallel")
    parser.add_argument("--build-timeout", type=int, default=3600, help="seconds per image build")
    parser.add_argument("--run-timeout", type=int, default=1800, help="seconds per cwltool run")
    parser.add_argument("--default-image", default=DEFAULT_IMAGE)
    parser.add_argument("--cwltool", default=shutil.which("cwltool") or "cwltool")
    parser.add_argument("--keep-images", action="store_true",
                        help="keep the per-app images (default: removed after the run)")
    parser.add_argument("--no-cache", action="store_true",
                        help="build every app image without Docker's build cache (the base image is still used)")
    parser.add_argument("--report-only", action="store_true",
                        help="only rewrite results.csv and summary.md from results.jsonl and environment.json in --out")
    parser.add_argument("--compare", type=Path, metavar="RESULTS_JSONL",
                        help="also write comparison-<dir>.md: what differs from this other run")
    parser.add_argument("--github-token", default=os.environ.get("GITHUB_TOKEN"))
    args = parser.parse_args(argv)
    args.input = args.input.resolve()
    args.out = args.out.resolve()
    if not args.input.is_file():
        parser.error(f"test input not found: {args.input}")
    return args


def report(args: argparse.Namespace) -> str:
    results = load_results(args.out / "results.jsonl")
    environment = json.loads((args.out / "environment.json").read_text())
    summary = write_reports(args.out, list(results.values()), environment)
    if args.compare:
        summary += "\n" + write_comparison(args.out, results, args.compare)
    return summary


def record_environment(args: argparse.Namespace) -> None:
    """The environment of the run, written once: a --resume keeps the one of the first start
    and warns when the environment has changed since."""
    path = args.out / "environment.json"
    environment = run_environment(args)
    if args.resume and path.exists():
        recorded = json.loads(path.read_text())
        changed = {k for k in environment if recorded.get(k) != environment[k] and k != "jobs"}
        if changed:
            print(f"warning: changed since the run started: {', '.join(sorted(changed))}", file=sys.stderr)
        return
    path.write_text(json.dumps(environment, indent=2) + "\n")


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    if args.report_only:
        print(report(args))
        return 0
    record_environment(args)
    session = github_session(args.github_token)

    limit = session.get(f"{API}/rate_limit", timeout=30)
    if limit.status_code == 401:
        print("GITHUB_TOKEN is invalid (401 from GitHub)", file=sys.stderr)
        return 1
    remaining = limit.json()["resources"]["core"]["remaining"]
    print(f"GitHub API requests remaining: {remaining}")

    repos = list_repositories(session)
    print(f"{len(repos)} repositories in github.com/{ORG}")
    if args.only:
        repos = [r for r in repos if r["name"] in args.only]

    results_path = args.out / "results.jsonl"
    done = load_results(results_path) if args.resume else {}
    if not args.resume:
        results_path.unlink(missing_ok=True)
    todo = [r for r in repos if r["name"] not in done]
    write_lock = threading.Lock()

    def evaluate(repo: dict) -> None:
        try:
            result = Result(
                repo=repo["name"],
                url=repo["html_url"],
                category=classify(session, repo),
                archived=repo["archived"],
                fork=repo["fork"],
            )
            if in_scope(asdict(result)):
                result = evaluate_app(result, args)
        except Exception as exc:
            # a failure of the harness or the network says nothing about the app: it is not
            # recorded, so --resume evaluates the app again, and the other apps go on
            print(f"[ harness error] {repo['name']}: {exc!r} - rerun with --resume", flush=True)
            return
        result.finished_at = datetime.now(timezone.utc).isoformat()
        with write_lock:
            with results_path.open("a") as fh:
                fh.write(json.dumps(asdict(result)) + "\n")
            print(f"[{result.status:>14}] {result.repo} ({result.category})", flush=True)

    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(evaluate, todo))

    print("\n" + report(args))
    return 0


if __name__ == "__main__":
    sys.exit(main())
