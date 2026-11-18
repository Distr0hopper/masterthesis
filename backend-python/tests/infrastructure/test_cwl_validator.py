"""The real cwltool --validate on documents as they arrive - one file, or a pipeline with the
files of its archive beside it."""

import asyncio
import time

import pytest

from app.infrastructure.cwl.cwl_validator import CwlValidator, _without_schemas

TOOL = "cwlVersion: v1.2\nclass: CommandLineTool\nbaseCommand: echo\ninputs: {inp: File}\noutputs: {}\n"
PIPELINE = (
    "cwlVersion: v1.2\nclass: Workflow\ninputs: {data: File}\noutputs: {}\n"
    "steps:\n  a:\n    run: cwl/a.cwl\n    in: {inp: data}\n    out: []\n"
)


def validate(root: str, files: dict[str, str]) -> None:
    asyncio.run(CwlValidator().validate(root, files))


def test_a_valid_tool_and_a_valid_archive_pass() -> None:
    validate("tool.cwl", {"tool.cwl": TOOL})
    validate("pipeline.cwl", {"pipeline.cwl": PIPELINE, "cwl/a.cwl": TOOL})


def test_an_invalid_document_is_refused_with_where_and_why() -> None:
    with pytest.raises(ValueError) as refused:
        validate("tool.cwl", {"tool.cwl": TOOL.replace("inp: File", "inp: Fiel")})

    report = str(refused.value)
    assert "tool.cwl:4" in report and "unknown identifier 'Fiel'" in report
    # the temporary folder it ran in is no part of the message
    assert "cwl-validate-" not in report


def test_a_step_file_the_archive_lacks_is_refused() -> None:
    with pytest.raises(ValueError, match="undefined reference"):
        validate("pipeline.cwl", {"pipeline.cwl": PIPELINE})


def test_a_path_out_of_the_folder_is_not_written() -> None:
    # the step file only exists outside the folder - so for cwltool it does not exist
    with pytest.raises(ValueError, match="undefined reference"):
        validate("pipeline.cwl", {"pipeline.cwl": PIPELINE, "../cwl/a.cwl": TOOL})


def test_schemas_are_commented_out_line_for_line() -> None:
    document = (
        "cwlVersion: v1.2\n$schemas:\n  - http://example.org/a.owl\n- http://example.org/b.owl\n"
        "$namespaces: {edam: http://edamontology.org/}\nclass: CommandLineTool\n"
    )
    stripped = _without_schemas(document)

    assert stripped.count("\n") == document.count("\n")
    assert stripped.splitlines()[1:4] == [
        "#$schemas:",
        "#  - http://example.org/a.owl",
        "#- http://example.org/b.owl",
    ]
    assert "$namespaces: {edam" in stripped and "#$namespaces" not in stripped


def test_an_unreachable_ontology_does_not_hold_the_validation() -> None:
    # 10.255.255.1 never answers - loading it held cwltool for over a minute
    unreachable = TOOL.replace("class:", '$schemas: ["http://10.255.255.1/formats.owl"]\nclass:')
    started = time.monotonic()
    validate("tool.cwl", {"tool.cwl": unreachable})
    assert time.monotonic() - started < 20
