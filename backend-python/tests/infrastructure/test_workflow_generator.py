import yaml

from app.infrastructure.cwl.workflow_generator import (
    PortSpec,
    build_workflow_document,
    generate_workflow_inputs_yaml,
    run_filenames,
)

THIN = PortSpec(name="Thin Data", file_inputs={"input_rds": "File"}, outputs={"output_rds": "File"})
OUTLIERS = PortSpec(name="Remove Outliers", file_inputs={"input_rds": "File"}, outputs={"output_rds": "File"})
MERGE = PortSpec(name="Merge", file_inputs={"tracks": "File[]"}, outputs={"merged": "File"})


def node(node_id: str, component_id: str) -> dict:
    return {"id": node_id, "data": {"componentId": component_id, "parameterValues": {}}}


def edge(source: str, target: str) -> dict:
    return {"source": source, "target": target, "sourceHandle": "output_rds", "targetHandle": "input_rds"}


def test_only_unwired_inputs_become_job_entries() -> None:
    doc = build_workflow_document(
        "Thin and clean",
        [node("a", "thin"), node("b", "outliers")],
        [edge("a", "b")],
        {"thin": THIN, "outliers": OUTLIERS},
    )
    job = yaml.safe_load(generate_workflow_inputs_yaml("Thin and clean", doc))

    # the wired input of Remove Outliers is fed by Thin Data - only Thin Data's is open
    assert job == {"step_thin_data__input_rds": {"class": "File", "path": "/path/to/input_rds"}}
    # and it matches the .cwl's own inputs exactly
    assert set(job) == set(doc["inputs"])


def test_array_input_gets_a_list_of_files() -> None:
    doc = build_workflow_document("Merge it", [node("m", "merge")], [], {"merge": MERGE})
    job = yaml.safe_load(generate_workflow_inputs_yaml("Merge it", doc))
    assert job == {"step_merge__tracks": [{"class": "File", "path": "/path/to/tracks"}]}


SPLIT = PortSpec(
    name="Split",
    file_inputs={"shapefile": "File"},
    outputs={"tiles": "File[]"},
    secondary_files={"shapefile": ["^.shx", "^.dbf", "^.prj", "^.cpg?"]},
)


def test_open_input_keeps_its_secondary_files() -> None:
    # the runner stages side files for the workflow input that takes the file in - without
    # them there, a step that requires them fails even with .shx/.dbf next to the .shp
    doc = build_workflow_document("Split it", [node("s", "split")], [], {"split": SPLIT})
    assert doc["inputs"]["step_split__shapefile"] == {
        "type": "File",
        "secondaryFiles": ["^.shx", "^.dbf", "^.prj", "^.cpg?"],
    }


def test_wired_input_needs_no_secondary_files_of_its_own() -> None:
    # fed by a step, the side files travel with the file - nothing to declare on the workflow
    feeder = PortSpec(name="Feed", outputs={"output_rds": "File"})
    split = PortSpec(name="Split", file_inputs={"input_rds": "File"}, secondary_files={"input_rds": ["^.shx"]})
    doc = build_workflow_document(
        "Feed and split", [node("f", "feed"), node("s", "split")], [edge("f", "s")], {"feed": feeder, "split": split}
    )
    assert doc["inputs"] == {}


def test_input_with_a_format_gets_it_on_the_file() -> None:
    # cwltool refuses a file without the format the workflow input declares
    doc = {"inputs": {"step_c__raster": {"type": "File", "format": "https://example.org/formats#GeoTIFF"}}}
    job = yaml.safe_load(generate_workflow_inputs_yaml("With format", doc))
    assert job == {
        "step_c__raster": {
            "class": "File",
            "path": "/path/to/raster",
            "format": "https://example.org/formats#GeoTIFF",
        }
    }


def test_array_input_with_a_format_gets_it_on_its_element() -> None:
    doc = {"inputs": {"step_m__tracks": {"type": "File[]", "format": "https://example.org/formats#GeoTIFF"}}}
    job = yaml.safe_load(generate_workflow_inputs_yaml("Merge with format", doc))
    assert job == {
        "step_m__tracks": [
            {"class": "File", "path": "/path/to/tracks", "format": "https://example.org/formats#GeoTIFF"}
        ]
    }


def test_fully_wired_workflow_yields_an_empty_job() -> None:
    doc = {"inputs": {}}
    text = generate_workflow_inputs_yaml("Closed", doc)
    assert yaml.safe_load(text) == {}
    assert "needs no input files" in text


def test_header_names_the_matching_workflow_file() -> None:
    doc = build_workflow_document("Thin and clean", [node("a", "thin")], [], {"thin": THIN})
    assert "cwltool thin-and-clean.cwl thin-and-clean-inputs.yaml" in generate_workflow_inputs_yaml(
        "Thin and clean", doc
    )


FILTER = PortSpec(
    name="Filter",
    file_inputs={"input_rds": "File"},
    outputs={"output_rds": "File"},
    config_inputs={"threshold": "double", "mode": "{'type': 'enum'}", "label": "string", "seed": "int", "spec": "Spec"},
    config_types={
        "threshold": "double",
        "mode": {"type": "enum", "name": "Mode", "symbols": ["fast", "exact"]},
        "label": "string?",
        "seed": "int",
        "spec": "types.yml#Spec",
    },
    config_defaults={"threshold": 0.5, "mode": "fast"},
)


def filter_node(values: dict[str, str]) -> dict:
    return {"id": "f", "data": {"componentId": "filter", "parameterValues": values}}


def test_config_becomes_a_workflow_input_defaulting_to_the_configured_value() -> None:
    doc = build_workflow_document("Filter it", [filter_node({"threshold": "0.9"})], [], {"filter": FILTER})

    assert doc["inputs"]["step_filter__threshold"] == {"type": "double", "default": 0.9}
    assert doc["steps"]["step_filter"]["in"]["threshold"] == "step_filter__threshold"
    # unconfigured: falls back to the component's own default
    assert doc["inputs"]["step_filter__mode"] == {
        "type": {"type": "enum", "symbols": ["fast", "exact"]},
        "default": "fast",
    }
    # no value anywhere: declared without a default, optional or not
    assert doc["inputs"]["step_filter__label"] == {"type": "string?"}
    assert doc["inputs"]["step_filter__seed"] == {"type": "int"}


def test_config_with_a_type_only_the_component_resolves_stays_a_step_default() -> None:
    doc = build_workflow_document("Filter it", [filter_node({"spec": "x"})], [], {"filter": FILTER})
    assert "step_filter__spec" not in doc["inputs"]
    assert doc["steps"]["step_filter"]["in"]["spec"] == {"default": "x"}


def test_job_file_lists_the_step_configuration_with_its_values() -> None:
    doc = build_workflow_document("Filter it", [filter_node({"threshold": "0.9"})], [], {"filter": FILTER})
    text = generate_workflow_inputs_yaml("Filter it", doc)
    job = yaml.safe_load(text)

    assert job == {
        "step_filter__input_rds": {"class": "File", "path": "/path/to/input_rds"},
        "step_filter__threshold": 0.9,
        "step_filter__mode": "fast",
        "step_filter__label": None,
        "step_filter__seed": None,
    }
    assert set(job) == set(doc["inputs"])
    assert "# seed (int, required)" in text
    assert "# mode (enum: fast, exact)" in text


LENGTH = PortSpec(
    name="Max Line Length",
    file_inputs={"lines": "File"},
    outputs={"maxLengthKm": "double", "result": "File", "log": "File?", "console": "stdout", "spec": "types.yml#Spec"},
)
LINES = PortSpec(name="Lines", file_inputs={"input_rds": "File"}, outputs={"lines_gpkg": "File?", "error_log": "File?"})


def test_unconsumed_outputs_of_any_type_are_workflow_outputs_with_their_declared_type() -> None:
    doc = build_workflow_document(
        "Longest",
        [node("l", "lines"), node("m", "length")],
        [{"source": "l", "target": "m", "sourceHandle": "lines_gpkg", "targetHandle": "lines"}],
        {"lines": LINES, "length": LENGTH},
    )

    # a value like the computed double is a result too, not just Files
    assert doc["outputs"]["step_max_line_length__maxLengthKm"] == {
        "type": "double",
        "outputSource": "step_max_line_length/maxLengthKm",
    }
    # an optional output stays optional - declared as File it fails a run that skips it
    assert doc["outputs"]["step_lines__error_log"]["type"] == "File?"
    assert doc["outputs"]["step_max_line_length__log"]["type"] == "File?"
    # stdout is a tool-only shorthand - outside the tool it is a File
    assert doc["outputs"]["step_max_line_length__console"]["type"] == "File"
    # consumed by the next step, so not a result
    assert "step_lines__lines_gpkg" not in doc["outputs"]


def test_an_output_type_only_the_component_resolves_is_still_collected_by_the_step() -> None:
    doc = build_workflow_document("Longest", [node("m", "length")], [], {"length": LENGTH})
    assert "step_max_line_length__spec" not in doc["outputs"]
    assert doc["steps"]["step_max_line_length"]["out"] == ["maxLengthKm", "result", "log", "console", "spec"]


def test_a_hand_written_workflows_inputs_are_listed_without_step_headings() -> None:
    doc = {
        "inputs": {
            "tracks": {"type": "File"},
            "step_filter__threshold": {"type": "double", "default": 0.5},
            "maxspeed": {"type": "double?"},
        }
    }
    text = generate_workflow_inputs_yaml("Hand made", doc)

    assert yaml.safe_load(text) == {
        "tracks": {"class": "File", "path": "/path/to/tracks"},
        "step_filter__threshold": 0.5,
        "maxspeed": None,
    }
    assert "# tracks (File)" in text
    assert "# step_filter" in text
    assert "# maxspeed (double?)" in text
    assert "#  of " not in text and "# maxspeed\n" not in text


EO = "https://dfg-sos.github.io/ontologies/eo-formats.owl"
EO_FORMAT = "https://dfg-sos.github.io/ontologies/eo-formats#"
OTHER = "https://example.org/formats.owl"


def test_workflow_ports_carry_the_formats_of_one_ontology() -> None:
    read = PortSpec(
        name="Read",
        file_inputs={"input_rds": "File"},
        outputs={"output_rds": "File"},
        formats={"input_rds": EO_FORMAT + "GeoJSON", "output_rds": EO_FORMAT + "GeoJSON"},
        ontology_url=EO,
    )
    # a component of another ontology: its format can't be stored under EO, so it is left out
    other = PortSpec(
        name="Other",
        file_inputs={"input_rds": "File"},
        outputs={"output_rds": "File"},
        formats={"input_rds": "https://example.org/formats#Csv"},
        ontology_url=OTHER,
    )
    doc = build_workflow_document("Both", [node("a", "read"), node("b", "other")], [], {"read": read, "other": other})

    assert doc["$schemas"] == [EO]
    assert doc["inputs"]["step_read__input_rds"]["format"] == EO_FORMAT + "GeoJSON"
    assert doc["outputs"]["step_read__output_rds"]["format"] == EO_FORMAT + "GeoJSON"
    assert "format" not in doc["inputs"]["step_other__input_rds"]


def test_a_workflow_of_unformatted_ports_names_no_ontology() -> None:
    doc = build_workflow_document("Thin", [node("a", "thin")], [], {"thin": THIN})
    assert "$schemas" not in doc
    assert "format" not in doc["inputs"]["step_thin_data__input_rds"]


def test_a_run_filename_is_the_component_name_unless_two_would_share_it() -> None:
    assert run_filenames([("a", "Remove Outliers", 1), ("b", "Thin Data", 3)]) == {
        "a": "remove-outliers.cwl",
        "b": "thin-data.cwl",
    }
    # two versions of one lineage share its name - each gets its version
    assert run_filenames([("a", "remove-outliers", 1), ("b", "remove-outliers", 2), ("a", "remove-outliers", 1)]) == {
        "a": "remove-outliers-v1.cwl",
        "b": "remove-outliers-v2.cwl",
    }
    # names that slug alike, at one version, or without one: a number on top
    assert run_filenames(
        [("a", "Remove Outliers", 1), ("b", "remove_outliers", 1), ("c", "remove-outliers", None)]
    ) == {
        "a": "remove-outliers-v1.cwl",
        "b": "remove-outliers-v1-2.cwl",
        "c": "remove-outliers.cwl",
    }
    # a filename the document already runs stays as it is
    assert run_filenames([("a", "a", None)], taken=["a.cwl"]) == {"a": "a-2.cwl"}
