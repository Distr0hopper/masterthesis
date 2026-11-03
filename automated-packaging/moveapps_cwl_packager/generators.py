"""Generate Dockerfile, CWL CommandLineTool, and inputs.yaml."""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote

import yaml

# Where the per-app image puts the app's RFunction.R and the files it bundles
APP_HOME = "/home/moveapps/co-pilot-r"
USER_APP_FILE_HOME_DIR = f"{APP_HOME}/data/auxiliary/user-files"
# Where the SDK's getAuxiliaryFilePath() falls back to the files an app bundles: the
# USER_APP_FILE_HOME_DIR the CWL sets, plus the SDK's default "/provided-app-files/"
PROVIDED_APP_FILES_DIR = f"{USER_APP_FILE_HOME_DIR}/provided-app-files"

# ---------------------------------------------------------------------------
# Type mapping
# ---------------------------------------------------------------------------

_APPSPEC_TO_CWL: dict[str, str] = {
    "INTEGER": "int",
    "DOUBLE": "double",
    "FLOAT": "double",
    "STRING": "string",
    "BOOLEAN": "boolean",
    "CHECKBOX": "boolean",  
    "TIMESTAMP": "string",
    "DROPDOWN": "string",
    "RADIOBUTTON": "string",
    "INSTANT": "string",
}


# Settings whose value is a file the user uploads on MoveApps. The packager cannot pass one in
# (the SDK expects it inside the image, see the README), so the input stays - the app gets
# null for it, as without an upload - but says that it is not supported.
FILE_SETTING_TYPES = {"USER_FILE", "LOCAL_FILE"}
FILE_SETTING_NOTE = "Not supported: a file for this setting cannot be passed in, the app runs without one."


def _is_file_setting(appspec_type: str) -> bool:
    return appspec_type.upper() in FILE_SETTING_TYPES


def _cwl_type(appspec_type: str, optional: bool) -> str:
    base = _APPSPEC_TO_CWL.get(appspec_type.upper(), "string")
    return f"{base}?" if optional else base


# ---------------------------------------------------------------------------
# PyYAML helpers — force literal block scalars for JS expressions
# ---------------------------------------------------------------------------


class _LiteralStr(str):
    """String subclass that PyYAML renders as a literal block scalar (|)."""


def _literal_representer(
    dumper: yaml.Dumper, data: _LiteralStr
) -> yaml.ScalarNode:
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")


def _make_dumper() -> type[yaml.Dumper]:
    class _Dumper(yaml.Dumper):
        pass

    _Dumper.add_representer(_LiteralStr, _literal_representer)
    # Keep None as empty (null)
    _Dumper.add_representer(
        type(None),
        lambda d, _: d.represent_scalar("tag:yaml.org,2002:null", ""),
    )
    return _Dumper


# ---------------------------------------------------------------------------
# Dockerfile-Content  (single per-app image extending the shared SDK base)
# Content goes into the generated .cwl file under DockerRequirement: dockerFile
# ---------------------------------------------------------------------------


def generate_dockerfile_content(
    default_image: str,
    raw_base_url: str,
    r_packages: list[str] | None = None,
    provided_files: list[tuple[str, str]] | None = None,
) -> str:
    """provided_files: (path in the repository, path below PROVIDED_APP_FILES_DIR) per file."""
    lines = [f"FROM --platform=linux/amd64 {default_image}", ""]
    if r_packages:
        pkg_vec = ", ".join(f'"{p}"' for p in r_packages)
        # No repos argument: the default image (rocker) pins a dated P3M snapshot with Linux
        # binaries, so packages install fast and in fixed versions. install.packages() only
        # warns when a package fails, so the build checks again and fails with the names.
        install_cmd = (
            f"RUN R -e 'options(timeout = 600); pkgs <- c({pkg_vec}); "
            "installed <- function() sapply(pkgs, requireNamespace, quietly = TRUE); "
            "missing <- pkgs[!installed()]; "
            "if (length(missing)) install.packages(missing); "
            "missing <- pkgs[!installed()]; "
            "if (length(missing)) { message(\"R packages could not be installed: \", "
            "paste(missing, collapse = \", \")); quit(status = 1) }'"
        )
        lines += [install_cmd, ""]
    lines += [
        f"ADD --chown=moveapps:staff {raw_base_url}/RFunction.R {APP_HOME}/RFunction.R",
        f"RUN chmod o+r {APP_HOME}/RFunction.R",
        "",
    ]
    if provided_files:
        # MoveApps bundles them with the app (appspec.json providedAppFiles); the JSON form
        # of ADD keeps file names with spaces intact
        for source, target in provided_files:
            url = f"{raw_base_url}/{quote(source)}"
            lines.append(f'ADD --chown=moveapps:staff ["{url}", "{PROVIDED_APP_FILES_DIR}/{target}"]')
        # cwltool runs the container as the host user, so the files must be world-readable
        lines += [f"RUN chmod -R o+rX {PROVIDED_APP_FILES_DIR}", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CWL CommandLineTool
# ---------------------------------------------------------------------------


def _build_js_entry(settings: list[dict]) -> _LiteralStr:
    """Build the JavaScript expression for InitialWorkDirRequirement entry."""
    if not settings:
        pairs = "    // no parameters"
    else:
        # quoted key and bracket access: an appspec id is no JS identifier in general,
        # "loc.err" or "auxiliary-file-a" would be a syntax error as inputs.loc.err
        pairs = ",\n".join(
            f"    {json.dumps(s['id'])}: inputs[{json.dumps(s['id'])}]" for s in settings
        )
    js = f"${{\n  return JSON.stringify({{\n{pairs}\n  }});\n}}"
    return _LiteralStr(js)


# The runtime contract of MoveApps: the moveapps SDK package reads the app's input, output,
# configuration and file locations from these environment variables, so the CWL sets them
# directly instead of a start script writing them to a .env file
_SDK_ENVIRONMENT = {
    "SOURCE_FILE": "$(inputs.input_rds.path)",
    "OUTPUT_FILE": "$(runtime.outdir)/output.rds",
    "ERROR_FILE": "$(runtime.outdir)/error.log",
    "APP_ARTIFACTS_DIR": "$(runtime.outdir)/artifacts/",
    "USER_APP_FILE_HOME_DIR": USER_APP_FILE_HOME_DIR,
    # a path to the file below: the SDK reads it with jsonlite::fromJSON, which takes one
    "CONFIGURATION": "$(runtime.outdir)/app-configuration.json",
    "PRINT_CONFIGURATION": "yes",
    "LOG_LEVEL_SDK": "INFO",
}


# What is left of the template's sdk.R: its dotenv::load_dot_env() is replaced by the
# EnvVarRequirement, remotes::install_github() is not needed (the package is in the base image,
# and cwltool runs without network), and clearRecentOutput() not either, since a CWL run starts
# in an empty directory - which also has no artifacts directory yet. runMoveAppsApp() is the
# SDK's own entry point: it reads configuration and input, calls rFunction and stores the result.
_RUN_R = _LiteralStr(
    "library(moveapps)\n"
    "logger.init()\n"
    'dir.create(Sys.getenv("APP_ARTIFACTS_DIR"), showWarnings = FALSE)\n'
    f'source("{APP_HOME}/RFunction.R")\n'
    "runMoveAppsApp()\n"
)


def generate_cwl(
    app_name: str,
    settings: list[dict],
    dockerfile_content: str,
) -> str:
    """Return a CWL v1.2 CommandLineTool document as a YAML string."""

    # Build inputs dict — input_rds first, then app parameters
    inputs: dict[str, Any] = {
        "input_rds": {
            "type": "File",
            # no inputBinding: the SDK takes the path from SOURCE_FILE
            "doc": "Input RDS file (MoveStack or move2 object)",
        }
    }

    for setting in settings:
        sid = setting["id"]
        raw_type = setting.get("type", "STRING")
        default_val = _appspec_default(setting)

        description = setting.get("description", "")
        if _is_file_setting(raw_type):
            description = f"{FILE_SETTING_NOTE} {description}".strip()
        entry: dict[str, Any] = {
            "type": _cwl_type(raw_type, optional=True),
            "doc": description,
        }
        if default_val is not None:
            entry["default"] = _coerce_default(default_val, raw_type)

        inputs[sid] = entry

    doc: dict[str, Any] = {
        "cwlVersion": "v1.2",
        "class": "CommandLineTool",
        "requirements": {
            "InlineJavascriptRequirement": {},
            "DockerRequirement": {
                "dockerFile": dockerfile_content,
                "dockerImageId": app_name,
            },
            "EnvVarRequirement": {"envDef": _SDK_ENVIRONMENT},
            "InitialWorkDirRequirement": {
                "listing": [
                    {
                        "entryname": "app-configuration.json",
                        "entry": _build_js_entry(settings),
                    },
                    {"entryname": "run.R", "entry": _RUN_R},
                ]
            },
        },
        "baseCommand": ["Rscript", "run.R"],
        "inputs": inputs,
        # No error.log output: the SDK writes it only when the app fails and then re-throws,
        # so the step fails and cwltool collects no outputs - the R error is in cwltool's log
        "outputs": {
            "output_rds": {
                "type": "File",
                "outputBinding": {"glob": "output.rds"},
            },
            "artifacts": {
                "type": {"type": "array", "items": "File"},
                "outputBinding": {"glob": "artifacts/*"},
            },
        },
    }

    Dumper = _make_dumper()
    return yaml.dump(
        doc,
        Dumper=Dumper,
        default_flow_style=False,
        allow_unicode=True,
        sort_keys=False,
        width=120,
    )


def _appspec_default(setting: dict) -> Any:
    """The setting's defaultValue from appspec.json - the only source of defaults, since
    app-configuration.json is optional in a MoveApps repo. None when it declares none."""
    value = setting.get("defaultValue")
    return None if value is None or value == "" else value


def _coerce_default(value: Any, appspec_type: str) -> Any:
    """Return value in the appropriate Python type for the given appspec type."""
    t = appspec_type.upper()
    if t == "INTEGER":
        try:
            return int(value)
        except (TypeError, ValueError):
            return value
    if t in ("DOUBLE", "FLOAT"):
        try:
            return float(value)
        except (TypeError, ValueError):
            return value
    if t in ("BOOLEAN", "CHECKBOX"):
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.lower() in ("true", "1", "yes")
        return bool(value)
    # STRING, TIMESTAMP, DROPDOWN, RADIOBUTTON → keep as string
    return str(value)


def generate_inputs_yaml(settings: list[dict]) -> str:
    """Return a CWL inputs YAML pre-filled with the appspec.json defaults. A setting without
    one is left null and says so, rather than given a made-up value that would run silently."""
    lines = ["input_rds:", "  class: File", "  path: /path/to/your/input.rds"]
    for setting in settings:
        sid = setting["id"]
        raw_type = setting.get("type", "STRING")
        default_val = _appspec_default(setting)
        if _is_file_setting(raw_type):
            lines.append(f"{sid}: null  # {raw_type.upper()}, not supported: a file cannot be passed in")
            continue
        if default_val is None:
            lines.append(f"{sid}: null  # {_cwl_type(raw_type, optional=False)}, no default in appspec.json - set a value")
            continue
        value = yaml.dump(
            {sid: _coerce_default(default_val, raw_type)},
            default_flow_style=False,
            allow_unicode=True,
            sort_keys=False,
            width=120,
        )
        lines.append(value.rstrip("\n"))
    return "\n".join(lines) + "\n"
