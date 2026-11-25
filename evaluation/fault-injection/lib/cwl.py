"""The plain-CWL side of a case: the same workflow written by hand, without the repository,
and what cwltool makes of it - and of the archive the repository exported, if it did."""

import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
REPO = HERE.parent.parent
CWLTOOL = REPO / "backend-python/.venv/bin/cwltool"
COMPONENTS = HERE / "components"

#: (source node, source port, target node, target port)
Edge = tuple[str, str, str, str]


def cwltool(args: list[str], cwd: Path, log: Path, timeout: int = 600) -> dict:
    # IPv4 only, see ipv4/sitecustomize.py
    env = {**os.environ, "PYTHONPATH": str(HERE / "ipv4")}
    try:
        proc = subprocess.run([str(CWLTOOL), *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as err:
        log.write_text(f"timeout after {timeout} s\n{err.stdout or ''}\n--- stderr ---\n{err.stderr or ''}")
        return {"exitCode": None, "message": f"timeout after {timeout} s"}
    log.write_text(proc.stdout + "\n--- stderr ---\n" + proc.stderr)
    # cwltool logs to stderr, but a validation failure lands on stdout
    lines = [line for line in (proc.stderr + proc.stdout).splitlines() if line.strip()]
    hits = [line for line in lines if any(k in line for k in ("ERROR", "error", "incompatible", "Invalid", "not "))]
    return {"exitCode": proc.returncode, "message": (hits or lines or [""])[-1][:300]}


def reference_workflow(nodes: dict[str, str], edges: list[Edge]) -> dict:
    """The canvas written by hand in plain CWL: one step per node, running the component file,
    wired exactly like the edges - no check of the repository involved. Like the generator,
    an input no edge feeds becomes a workflow input, and an output no edge consumes a
    workflow output. Several edges into one input become a list of sources, as written by
    hand - without the MultipleInputFeatureRequirement that would allow it. `run:` names
    the component file relative to the workflow, which lies next to copies of them (check)."""
    steps, inputs, outputs = {}, {}, {}
    for node_id, stem in nodes.items():
        text = (COMPONENTS / f"{stem}.cwl").read_text()
        outs = _ports(text, "outputs")
        steps[node_id] = {"run": f"{stem}.cwl", "in": {}, "out": outs}
        for out in outs:
            if not any(s == node_id and sp == out for s, sp, _, _ in edges):
                outputs[f"{node_id}_{out}"] = {"type": "Any", "outputSource": f"{node_id}/{out}"}
        for inp in _ports(text, "inputs"):
            if not any(t == node_id and tp == inp for _, _, t, tp in edges):
                # declared as the port is, side files included - what a correct hand-written
                # workflow input needs so the runner stages them
                declaration = {"type": _port_field(text, inp, "type") or "Any"}
                if side := _port_field(text, inp, "secondaryFiles"):
                    declaration["secondaryFiles"] = [s.strip() for s in side.strip("[]").split(",")]
                inputs[f"{node_id}_{inp}"] = declaration
                steps[node_id]["in"][inp] = f"{node_id}_{inp}"
    for s, sp, t, tp in edges:
        sources = [e for e in edges if e[2] == t and e[3] == tp]
        steps[t]["in"][tp] = f"{s}/{sp}" if len(sources) == 1 else [f"{e[0]}/{e[1]}" for e in sources]
    return {"cwlVersion": "v1.2", "class": "Workflow", "inputs": inputs, "outputs": outputs, "steps": steps}


def _ports(tool_text: str, section: str) -> list[str]:
    """Top-level port names under `inputs:`/`outputs:` of a test component (two-space indent)."""
    names, inside = [], False
    for line in tool_text.splitlines():
        if line.startswith(f"{section}:"):
            inside = not line.rstrip().endswith("[]")
            continue
        if inside:
            if line and not line.startswith(" "):
                break
            if line.startswith("  ") and not line.startswith("   ") and line.rstrip().endswith(":"):
                names.append(line.strip()[:-1])
    return names


def check(case_dir: Path, nodes: dict[str, str], edges: list[Edge], run: bool = True) -> dict:
    """cwltool on the reference workflow (reference/) and, if case_dir holds an export.zip,
    on the exported archive (exported/): --validate, then a run if it is valid."""
    ref = case_dir / "reference"
    ref.mkdir(exist_ok=True)
    # copies of the component files: the folder runs on its own, on any machine
    for stem in set(nodes.values()):
        shutil.copy(COMPONENTS / f"{stem}.cwl", ref / f"{stem}.cwl")
    workflow = reference_workflow(nodes, edges)
    (ref / "workflow.cwl").write_text(json.dumps(workflow, indent=2))
    result = {"reference": {"validate": cwltool(["--validate", "workflow.cwl"], ref, ref / "validate.log")}}
    if run and result["reference"]["validate"]["exitCode"] == 0:
        job = []
        if workflow["inputs"]:
            # filled the way a user would: a placeholder file per File input, a value per setting
            (ref / "job.json").write_text(json.dumps(_reference_job(ref, nodes, workflow), indent=2))
            job = ["job.json"]
        result["reference"]["run"] = cwltool(["--outdir", "out", "workflow.cwl", *job], ref, ref / "run.log")
    result.update(check_exported(case_dir, run, _side_files(nodes)))
    return result


def check_exported(case_dir: Path, run: bool = True, side_files: dict[str, list[str]] | None = None) -> dict:
    """cwltool on case_dir/export.zip, if there is one: {"exported": ...} or {}. side_files
    as in fill_job."""
    result = {}
    archive = case_dir / "export.zip"
    if archive.exists():
        exp = case_dir / "exported"
        with zipfile.ZipFile(archive) as z:
            z.extractall(exp)
        main = _main_workflow(exp)
        inputs = sorted(exp.rglob("*inputs.yaml"))
        result["exported"] = {"files": sorted(str(p.relative_to(exp)) for p in exp.rglob("*") if p.is_file())}
        if main:
            result["exported"]["validate"] = cwltool(["--validate", str(main)], exp, exp / "validate.log")
            job = inputs[0].read_text() if inputs else ""
            result["exported"]["inputsYaml"] = job
            needs_files = _job_body(job) not in ("", "{}")
            if run and result["exported"]["validate"]["exitCode"] == 0:
                job_args = [str(inputs[0])] if inputs else []
                if needs_files:
                    # filled as its comment says: replace each placeholder path, set each
                    # setting - nothing else, so what the job file forgets shows in the run
                    filled = exp / "job-filled.yaml"
                    filled.write_text(fill_job(job, exp / "inputs", side_files))
                    result["exported"]["filledJob"] = filled.read_text()
                    job_args = [str(filled)]
                result["exported"]["run"] = cwltool(["--outdir", "out", str(main), *job_args], exp, exp / "run.log")
    return result


def check_files(case_dir: Path, files: dict[str, str], main: str = "workflow.cwl") -> dict:
    """cwltool --validate on exactly these files (e.g. what an import uploaded), in
    case_dir/reference/."""
    ref = case_dir / "reference"
    ref.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (ref / name).write_text(content)
    return {"reference": {"validate": cwltool(["--validate", main], ref, ref / "validate.log", timeout=120)}}


def fill_job(job: str, folder: Path, side_files: dict[str, list[str]] | None = None) -> str:
    """The generated job file filled in the way its comment asks: every `path: /path/to/x`
    points to a placeholder file folder/x, every required setting `null` gets a value of
    its type. Nothing is added to the file that it does not ask for. side_files ({port:
    secondaryFiles patterns}) are created next to a placeholder, as real data has them -
    whether the runner picks them up is the workflow's business."""
    folder.mkdir(exist_ok=True)
    side_files = side_files or {}
    lines, kind = [], None
    for line in job.splitlines():
        stripped = line.strip()
        if stripped.startswith("#") and "(" in stripped:
            kind = stripped.split("(", 1)[1].split(",")[0].split(")")[0].strip()
        if stripped.startswith("path: /path/to/"):
            target = folder / stripped.removeprefix("path: /path/to/")
            target.write_text("placeholder\n")
            for pattern in side_files.get(target.name, []):
                side_file(target, pattern).write_text("placeholder\n")
            line = line.replace(stripped, f"path: {target}")
        elif stripped.endswith(": null") and kind:
            value = {"int": "1", "long": "1", "float": "1.0", "double": "1.0", "boolean": "false"}.get(kind, '"x"')
            line = line.replace(": null", f": {value}")
        lines.append(line)
    return "\n".join(lines) + "\n"


def side_file(main: Path, pattern: str) -> Path:
    """The side file a secondaryFiles pattern names for main: `.aux.xml` is appended, each
    leading `^` strips one extension first (`^.shx` on roads.shp -> roads.shx), a trailing
    `?` (optional) is ignored."""
    pattern = pattern.rstrip("?")
    name = main.name
    while pattern.startswith("^"):
        pattern = pattern[1:]
        name = name.rsplit(".", 1)[0] if "." in name else name
    return main.with_name(name + pattern)


def _side_files(nodes: dict[str, str]) -> dict[str, list[str]]:
    """{port: secondaryFiles patterns} of every input of the nodes' components that has them."""
    found = {}
    for stem in set(nodes.values()):
        text = (COMPONENTS / f"{stem}.cwl").read_text()
        for port in _ports(text, "inputs"):
            if side := _port_field(text, port, "secondaryFiles"):
                found[port] = [s.strip() for s in side.strip("[]").split(",")]
    return found


def _reference_job(folder: Path, nodes: dict[str, str], workflow: dict) -> dict:
    """A correct job for the reference workflow - the baseline written by someone who knows
    CWL: a placeholder File per file input with the format its port declares and the side
    files it asks for, a value per setting. Unlike fill_job, nothing is left out."""
    job = {}
    for name in workflow["inputs"]:
        node_id, port = name.split("_", 1)
        text = (COMPONENTS / f"{nodes[node_id]}.cwl").read_text()
        port_type = _port_field(text, port, "type") or "Any"
        if port_type.startswith("File"):
            target = folder / "inputs" / port
            target.parent.mkdir(exist_ok=True)
            target.write_text("placeholder\n")
            value = {"class": "File", "path": str(target)}
            if fmt := _port_field(text, port, "format"):
                value["format"] = _expand(text, fmt)
            if side := _port_field(text, port, "secondaryFiles"):
                for pattern in side.strip("[]").split(","):
                    side_file(target, pattern.strip()).write_text("placeholder\n")
            job[name] = value
        else:
            job[name] = {"int": 1, "long": 1, "float": 1.0, "double": 1.0, "boolean": False}.get(port_type, "x")
    return job


def _port_field(tool_text: str, port: str, field: str) -> str | None:
    """A field (`type:`, `format:` …) of a top-level port of a test component."""
    lines = tool_text.splitlines()
    for i, line in enumerate(lines):
        if line == f"  {port}:":
            for following in lines[i + 1 :]:
                if not following.startswith("    "):
                    break
                if following.strip().startswith(f"{field}:"):
                    return following.split(":", 1)[1].strip()
    return None


def _expand(tool_text: str, value: str) -> str:
    """eo:GeoTIFF -> the full IRI, by the component's $namespaces."""
    prefix, _, local = value.partition(":")
    for line in tool_text.splitlines():
        if line.strip().startswith(f"{prefix}:") and "http" in line:
            return line.split(":", 1)[1].strip() + local
    return value


def _job_body(job: str) -> str:
    """The job file without its comment lines."""
    return "\n".join(line for line in job.splitlines() if not line.lstrip().startswith("#")).strip()


def _main_workflow(folder: Path) -> Path | None:
    for path in sorted(folder.rglob("*.cwl"), key=lambda p: len(p.parts)):
        if "class: Workflow" in path.read_text():
            return path
    return None
