# Test component of the fault injection (fault-injection/README.md). It does no real
# processing: it only declares the port and format that one injection case needs, and it
# runs with any CWL runner without a container.
cwlVersion: v1.2
class: CommandLineTool
label: EO Test Produce Vector
doc: Produces one placeholder file declared as eo:Vector and has no input.
baseCommand: [sh, -c]
arguments: ["echo placeholder > output.vector"]
inputs: []
outputs:
  vector:
    type: File
    format: eo:Vector
    outputBinding:
      glob: "output.vector"
$namespaces:
  eo: https://dfg-sos.github.io/ontologies/eo-formats#
$schemas:
  - https://dfg-sos.github.io/ontologies/releases/eo-formats/1.1.0/eo-formats.owl
