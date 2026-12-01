"""Repeat run of the case study (RQ4): the exported workflow "Längste Flugstrecke" is run
on two machines and the runs are compared - same CWL, same component versions, same app
code, same runtime environment, so the same content.

export   (where the repository runs) the case study draft of loadtest-0001, an identical
         copy of the case study canvas, exported through the API into
         <out>/archive.zip, with its SHA-256
run      (on each machine) unpacks the archive, fills the job file the way its comment asks,
         validates and runs the workflow with cwltool and records the environment: machine,
         cwltool and Docker version, the built images, the R packages in the app images, the
         outputs with their SHA-256 -> <out>/summary.json
compare  two run folders: what is equal, what differs

Standard library only, so it runs on load-generator as well:
  python3 evaluation/repeat-run/run_case_study.py export --out evaluation/repeat-run/results/export
  python3 evaluation/repeat-run/run_case_study.py run --archive <archive.zip> --input <input1.rds> --out <run dir>
  python3 evaluation/repeat-run/run_case_study.py compare <run dir 1> <run dir 2>
"""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
DRAFT = "cross-domain-workflow"
ACCOUNT = "loadtest-0001@example.org"

#: what the job file's comment asks to fill in or adjust, and nothing else: the input data,
#: and the step configuration the case study needs (case-study.md, 3.4). write-shapefile-lines
#: writes the lines GeoPackage that max-line-length reads only with lins and gpkg on.
SETTINGS = {
    "step_removeoutliers__maxspeed": "10",
    "step_write_shapefile_lines__lins": "true",
    "step_write_shapefile_lines__gpkg": "true",
}

#: the images cwltool builds from the dockerFile of each tool (their dockerImageId)
APP_IMAGES = ["removeoutliers", "write-shapefile", "max-line-length"]
R_IMAGES = ["removeoutliers", "write-shapefile"]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sh(*args: str, check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(list(args), capture_output=True, text=True, check=check)


# ---------------------------------------------------------------- export


def export(args: argparse.Namespace) -> None:
    sys.path.insert(0, str(HERE.parent / "benchmark"))
    from seed_users import call, login

    token = login(args.api, args.mailhog, ACCOUNT)
    _, drafts = call("GET", f"{args.api}/workflow-drafts", token=token)
    draft = next(d for d in drafts if d["name"] == DRAFT)
    status, content = call("GET", f"{args.api}/workflow-drafts/{draft['id']}/export", token=token, raw=True)
    if status != 200:
        raise SystemExit(f"export failed: {status} {content}")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "archive.zip").write_bytes(content)
    commit = sh("git", "-C", str(HERE.parent), "rev-parse", "--short", "HEAD").stdout.strip()
    meta = {
        "draftId": draft["id"],
        "account": ACCOUNT,
        "exportedAt": datetime.now(UTC).isoformat(),
        "commit": commit,
        "sha256": sha256(out / "archive.zip"),
    }
    (out / "export.json").write_text(json.dumps(meta, indent=2))
    print(json.dumps(meta, indent=2))


# ---------------------------------------------------------------- run


def fill_job(job: str, input_rds: Path, settings: dict[str, str] = SETTINGS) -> str:
    """The generated job file with the input path and SETTINGS filled in - line by line, so the
    filled file differs from the generated one in exactly these lines. With the settings set in
    the builder's configuration panel, settings is empty and only the input path changes."""
    lines = []
    for line in job.splitlines():
        if line.strip() == "path: /path/to/input_rds":
            line = line.replace("/path/to/input_rds", str(input_rds))
        key = line.split(":", 1)[0]
        if key in settings:
            line = f"{key}: {settings[key]}"
        lines.append(line)
    return "\n".join(lines) + "\n"


def run(args: argparse.Namespace) -> None:
    out = Path(args.out).resolve()
    if out.exists():
        raise SystemExit(f"{out} exists - every run gets a folder of its own")
    work = out / "workflow"
    work.mkdir(parents=True)
    archive = Path(args.archive).resolve()
    with zipfile.ZipFile(archive) as z:
        z.extractall(work)
    main = next(p for p in work.glob("*.cwl") if "class: Workflow" in p.read_text())
    generated = next(work.glob("*-inputs.yaml"))
    input_rds = Path(args.input).resolve()
    (work / "job.yaml").write_text(fill_job(generated.read_text(), input_rds, {} if args.keep_settings else SETTINGS))

    # absolute: cwltool runs inside the unpacked archive
    cwltool = str(Path(args.cwltool).resolve()) if "/" in args.cwltool else args.cwltool
    if args.fresh:
        # build every app image from the archive's dockerFile, not from a local leftover
        for image in APP_IMAGES:
            sh("docker", "rmi", "-f", image)
    env = {**os.environ}
    if args.ipv4:
        env["PYTHONPATH"] = str(HERE.parent / "fault-injection" / "ipv4")

    def cwl(name: str, *cwl_args: str) -> int:
        start = datetime.now(UTC)
        proc = subprocess.run([cwltool, *cwl_args], cwd=work, env=env, capture_output=True, text=True)
        (out / f"{name}.log").write_text(proc.stdout + "\n--- stderr ---\n" + proc.stderr)
        timings[name] = round((datetime.now(UTC) - start).total_seconds(), 1)
        return proc.returncode

    timings: dict[str, float] = {}
    validate = cwl("validate", "--validate", main.name)
    run_exit = cwl("run", "--outdir", str(out / "outputs"), main.name, "job.yaml") if validate == 0 else None
    result = {}
    if run_exit == 0:
        result = json.loads((out / "run.log").read_text().split("\n--- stderr ---\n")[0])

    summary = {
        "startedAt": datetime.now(UTC).isoformat(),
        "machine": {
            "hostname": platform.node(),
            "arch": platform.machine(),
            "os": f"{platform.system()} {platform.release()}",
            "cwltool": sh(cwltool, "--version").stdout.strip(),
            "docker": sh("docker", "version", "--format", "{{.Server.Version}} ({{.Server.Arch}})").stdout.strip(),
        },
        "archive": {"path": str(archive), "sha256": sha256(archive)},
        "inputSha256": sha256(input_rds),
        "jobChanges": [
            line for line in (work / "job.yaml").read_text().splitlines() if line not in generated.read_text().splitlines()
        ],
        "freshImages": args.fresh,
        "seconds": timings,
        "validateExit": validate,
        "runExit": run_exit,
        "values": {k: v for k, v in result.items() if not isinstance(v, dict | list)},
        "outputs": {
            str(p.relative_to(out / "outputs")): sha256(p)
            for p in sorted((out / "outputs").rglob("*"))
            if p.is_file()
        }
        if (out / "outputs").exists()
        else {},
        "images": images(),
        "baseImages": base_images(work),
        "rPackages": {image: r_packages(image) for image in R_IMAGES},
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps({k: summary[k] for k in ("machine", "seconds", "validateExit", "runExit", "values")}, indent=2))


def images() -> dict[str, dict]:
    found = {}
    for image in APP_IMAGES:
        proc = sh("docker", "image", "inspect", image, "--format", "{{.Id}} {{.Architecture}} {{.Created}}")
        if proc.returncode == 0:
            image_id, arch, created = proc.stdout.split()
            found[image] = {"id": image_id, "arch": arch, "created": created}
    return found


def base_images(work: Path) -> list[str]:
    """Every FROM line of the archive's dockerFiles - the base images, pinned or not."""
    return sorted({m for f in work.rglob("*.cwl") for m in re.findall(r"FROM\s+(\S+(?:\s+\S+@\S+)?)", f.read_text())})


def r_packages(image: str) -> dict[str, str]:
    """{package: version} installed in an R app image."""
    proc = sh(
        # no --platform: with it Docker looks the local image up in the registry instead
        "docker", "run", "--rm", "--entrypoint", "Rscript", image, "-e",
        "ip <- installed.packages()[, c('Package', 'Version')]; cat(paste(ip[, 1], ip[, 2]), sep = '\\n')",
    )
    if proc.returncode != 0:
        return {"error": proc.stderr.strip()[-300:]}
    return dict(line.split(" ", 1) for line in proc.stdout.splitlines() if " " in line)


# ---------------------------------------------------------------- compare


def compare(args: argparse.Namespace) -> None:
    a, b = (json.loads((Path(p) / "summary.json").read_text()) for p in (args.first, args.second))
    report = {
        "machines": [a["machine"], b["machine"]],
        "sameArchive": a["archive"]["sha256"] == b["archive"]["sha256"],
        "sameInput": a["inputSha256"] == b["inputSha256"],
        # the input lies elsewhere on each machine - compared by file name, its content by SHA-256
        "sameJobChanges": _job(a) == _job(b),
        "bothRan": a["runExit"] == 0 and b["runExit"] == 0,
        "sameValues": a["values"] == b["values"],
        "values": [a["values"], b["values"]],
        "valueDifferences": _compare_json(a["values"], b["values"]).get("detail", ""),
        "sameBaseImages": a["baseImages"] == b["baseImages"],
        "outputs": {
            name: compare_output(name, Path(args.first) / "outputs", Path(args.second) / "outputs", a, b)
            for name in sorted(set(a["outputs"]) | set(b["outputs"]))
        },
        "rPackages": {
            image: {
                "equal": a["rPackages"].get(image) == b["rPackages"].get(image),
                "differing": sorted(
                    p
                    for p in set(a["rPackages"].get(image, {})) | set(b["rPackages"].get(image, {}))
                    if a["rPackages"].get(image, {}).get(p) != b["rPackages"].get(image, {}).get(p)
                ),
            }
            for image in R_IMAGES
        },
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False))


def compare_output(name: str, first: Path, second: Path, a: dict, b: dict) -> dict:
    """{"verdict", "detail"} for one output file of both runs:
    identical     - same bytes (SHA-256)
    same content  - the bytes differ, the content does not; detail says what differs
    differs       - the content differs; detail says where
    not compared  - the file is missing from a run folder (left out of the archive), so only
                    its SHA-256 from summary.json is known, and that differs
    Content is compared by file type: a GeoPackage table by table and row by row (SQLite),
    without the timestamp it keeps in gpkg_contents.last_change; a ZIP by the name and CRC of
    every entry, without the entries' dates; JSON by its values."""
    if a["outputs"].get(name) == b["outputs"].get(name):
        return {"verdict": "identical"}
    fa, fb = first / name, second / name
    if not (fa.exists() and fb.exists()):
        return {"verdict": "not compared", "detail": "not in both run folders (left out of the archive); SHA-256 differs"}
    if name.endswith(".gpkg"):
        return _compare_gpkg(fa, fb)
    if name.endswith(".zip"):
        return _compare_zip(fa, fb)
    if name.endswith(".json"):
        return _compare_json(json.loads(fa.read_text()), json.loads(fb.read_text()))
    return {"verdict": "differs", "detail": "SHA-256 differs"}


def _compare_gpkg(fa: Path, fb: Path) -> dict:
    import sqlite3

    def content(path: Path) -> tuple[dict, dict]:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        tables = [t for (t,) in con.execute("select name from sqlite_master where type='table'")]
        rows = {}
        for table in tables:
            columns = [c[1] for c in con.execute(f'pragma table_info("{table}")')]
            if table == "gpkg_contents":
                columns = [c for c in columns if c != "last_change"]
            quoted = ", ".join(f'"{c}"' for c in columns)
            rows[table] = sorted(con.execute(f'select {quoted} from "{table}"').fetchall(), key=repr)
        changed = dict(con.execute("select table_name, last_change from gpkg_contents").fetchall())
        con.close()
        return rows, changed

    (rows_a, changed_a), (rows_b, changed_b) = content(fa), content(fb)
    if rows_a == rows_b:
        return {
            "verdict": "same content",
            "detail": f"all {len(rows_a)} tables equal row by row; only gpkg_contents.last_change differs "
            f"({next(iter(changed_a.values()), '-')} vs {next(iter(changed_b.values()), '-')})",
        }
    differing = sorted(t for t in set(rows_a) | set(rows_b) if rows_a.get(t) != rows_b.get(t))
    return {"verdict": "differs", "detail": f"tables with different rows: {differing}"}


def _compare_zip(fa: Path, fb: Path) -> dict:
    with zipfile.ZipFile(fa) as za, zipfile.ZipFile(fb) as zb:
        entries_a = {i.filename: (i.CRC, i.file_size) for i in za.infolist()}
        entries_b = {i.filename: (i.CRC, i.file_size) for i in zb.infolist()}
        dates = (za.infolist()[0].date_time, zb.infolist()[0].date_time) if entries_a and entries_b else None
    if entries_a == entries_b:
        return {
            "verdict": "same content",
            "detail": f"all {len(entries_a)} entries equal (name, CRC, size); only the entries' dates differ {dates}",
        }
    differing = sorted(n for n in set(entries_a) | set(entries_b) if entries_a.get(n) != entries_b.get(n))
    return {"verdict": "differs", "detail": f"entries with different content: {differing}"}


def _compare_json(va: dict, vb: dict) -> dict:
    if va == vb:
        return {"verdict": "same content", "detail": "same values, different formatting"}
    keys = sorted(set(va) | set(vb))
    detail = []
    for key in keys:
        x, y = va.get(key), vb.get(key)
        if x == y:
            continue
        if isinstance(x, int | float) and isinstance(y, int | float):
            detail.append(f"{key}: {x} vs {y} (difference {abs(x - y):.3g})")
        else:
            detail.append(f"{key}: {x!r} vs {y!r}")
    return {"verdict": "differs", "detail": "; ".join(detail)}


def _job(summary: dict) -> list[str]:
    return [re.sub(r"path: .*/", "path: ", line) for line in summary["jobChanges"]]


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("export")
    p.add_argument("--api", default="http://localhost:8000")
    p.add_argument("--mailhog", default="http://localhost:8025")
    p.add_argument("--out", required=True)
    p = sub.add_parser("run")
    p.add_argument("--archive", required=True)
    p.add_argument("--input", required=True, help="automated-packaging/input-files/input1.rds")
    p.add_argument("--out", required=True)
    p.add_argument("--cwltool", default=shutil.which("cwltool") or "cwltool")
    p.add_argument("--fresh", action="store_true", help="remove the app images first, so cwltool builds them")
    p.add_argument("--ipv4", action="store_true", help="cwltool over IPv4 only (evaluation/fault-injection/ipv4)")
    p.add_argument("--keep-settings", action="store_true", help="keep the settings of the job file (set in the builder), fill in only the input path")
    p = sub.add_parser("compare")
    p.add_argument("first")
    p.add_argument("second")
    p.add_argument("--out")
    args = parser.parse_args()
    {"export": export, "run": run, "compare": compare}[args.command](args)


if __name__ == "__main__":
    main()
