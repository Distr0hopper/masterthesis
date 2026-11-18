"""cwltool --validate on CWL as it arrives - an uploaded tool or workflow, or one packaged
from a repository - so every CWL the repository stores has passed the reference
implementation's own check, not only this backend's reading of it."""

import asyncio
import posixpath
import re
import sys
import tempfile
from collections.abc import Mapping
from pathlib import Path

#: a stuck validation must not hold a request - real documents take about a second
_TIMEOUT_SECONDS = 60
#: what of cwltool's report is kept - its tail names the error, the head is context
_MAX_REPORT_CHARS = 3000
_ANSI = re.compile(r"\x1b\[[0-9;]*m")


class CwlValidator:
    """Runs cwltool in a subprocess, in a temporary folder holding the document and every
    file beside it - the other .cwl files its steps run and whatever it $imports - so
    references resolve exactly as they would in the downloaded archive.

    The ontologies `$schemas` names are not loaded: formats are the format service's to
    check, and loading them would make validation depend on the network - an unreachable
    one held cwltool for over a minute. `--skip-schemas` alone does not stop that, so the
    copies cwltool reads have their `$schemas` commented out (see _without_schemas).
    """

    @staticmethod
    def get_validator() -> "CwlValidator":
        return CwlValidator()

    async def validate(self, root: str, files: Mapping[str, str]) -> None:
        """Raises ValueError with cwltool's report when `files[root]` - read together with
        the other `files`, by their paths relative to it - is not valid CWL."""
        with tempfile.TemporaryDirectory(prefix="cwl-validate-") as folder:
            for path, content in files.items():
                target = _inside(folder, path)
                if target is None:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(_without_schemas(content) if path.endswith(".cwl") else content, encoding="utf-8")

            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-c",
                # not `python -m cwltool`, which exits 0 whatever it found - only main()'s
                # return value says whether the document is valid
                "import sys; from cwltool.main import main; sys.exit(main(sys.argv[1:]))",
                "--validate",
                "--skip-schemas",
                root,
                cwd=folder,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, stderr = await asyncio.wait_for(process.communicate(), _TIMEOUT_SECONDS)
            except TimeoutError:
                process.kill()
                await process.wait()
                raise ValueError(f"cwltool --validate did not finish within {_TIMEOUT_SECONDS} seconds") from None

            if process.returncode != 0:
                # cwltool logs to stderr and prints its verdict to stdout - the error may be in either
                output = stderr.decode(errors="replace") + "\n" + stdout.decode(errors="replace")
                raise ValueError(_report(output, folder))


_SCHEMAS_KEY = re.compile(r"""^["']?\$schemas["']?\s*:""")


def _without_schemas(cwl_content: str) -> str:
    """The document with its top-level `$schemas` entry commented out - the key and the
    lines of its value, which are indented or list items. Line for line, so cwltool's
    report still names the lines of the uploaded document."""
    lines = cwl_content.split("\n")
    in_schemas = False
    for i, line in enumerate(lines):
        if _SCHEMAS_KEY.match(line):
            in_schemas = True
        elif in_schemas and not (line.startswith((" ", "\t", "-")) or not line.strip()):
            in_schemas = False
        if in_schemas:
            lines[i] = f"#{line}"
    return "\n".join(lines)


def _inside(folder: str, path: str) -> Path | None:
    """Where `path` goes in `folder` - None for one that would end up outside it."""
    normalized = posixpath.normpath(path)
    if normalized.startswith(("../", "/")) or normalized == "..":
        return None
    return Path(folder, normalized)


def _report(output: str, folder: str) -> str:
    """cwltool's report without its colours, its INFO lines and the temporary folder in its
    paths (`file:///tmp/cwl-validate-…/t.cwl#x` reads `t.cwl#x`), cut to what fits a message."""
    output = _ANSI.sub("", output)
    # macOS reports /var/folders/... as /private/var/folders/... - drop either spelling
    for prefix in (
        f"file://{Path(folder).resolve()}/",
        f"file://{folder}/",
        f"{Path(folder).resolve()}/",
        f"{folder}/",
    ):
        output = output.replace(prefix, "")
    lines = [line for line in output.splitlines() if line.strip() and not line.startswith("INFO")]
    report = "\n".join(lines).strip() or "cwltool --validate rejected the document"
    return report if len(report) <= _MAX_REPORT_CHARS else "…" + report[-_MAX_REPORT_CHARS:]
