# Test component of the fault injection (fault-injection/README.md). It does no real
# processing: it only declares the port and format that one injection case needs, and it
# runs with any CWL runner without a container.
cwlVersion: v1.2
class: CommandLineTool
label: EO Test Produce COG
doc: Produces one placeholder file declared as eo:COG and has no input.
baseCommand: [sh, -c]
arguments: ["echo placeholder > output.cog.tif"]
inputs: []
outputs:
  cog:
    type: File
    format: eo:COG
    outputBinding:
      glob: "output.cog.tif"
$namespaces:
  eo: https://dfg-sos.github.io/ontologies/eo-formats#
$schemas:
  - https://dfg-sos.github.io/ontologies/releases/eo-formats/1.1.0/eo-formats.owl
