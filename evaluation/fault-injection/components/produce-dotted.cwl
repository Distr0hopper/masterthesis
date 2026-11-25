# Test component of the fault injection (fault-injection/README.md). It does no real
# processing: it only declares the port and format that one injection case needs, and it
# runs with any CWL runner without a container.
cwlVersion: v1.2
class: CommandLineTool
label: EO Test Produce Dotted Port
doc: Produces one placeholder file declared as eo:GeoTIFF on an output whose name has a dot, like the loc.err settings of MoveApps (X4).
baseCommand: [sh, -c]
arguments: ["echo placeholder > output.tif"]
inputs: []
outputs:
  loc.err:
    type: File
    format: eo:GeoTIFF
    outputBinding:
      glob: "output.tif"
$namespaces:
  eo: https://dfg-sos.github.io/ontologies/eo-formats#
$schemas:
  - https://dfg-sos.github.io/ontologies/releases/eo-formats/1.1.0/eo-formats.owl
