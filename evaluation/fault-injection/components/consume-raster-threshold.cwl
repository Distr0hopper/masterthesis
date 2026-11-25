# Test component of the fault injection (fault-injection/README.md). It does no real
# processing: it only declares the port and format that one injection case needs, and it
# runs with any CWL runner without a container.
cwlVersion: v1.2
class: CommandLineTool
label: EO Test Consume Raster Threshold
doc: Like Consume Raster, plus a required integer setting without a default (X5).
baseCommand: [wc, -c]
inputs:
  raster:
    type: File
    format: eo:Raster
    inputBinding:
      position: 1
  threshold:
    type: int
stdout: report.txt
outputs:
  report:
    type: stdout
$namespaces:
  eo: https://dfg-sos.github.io/ontologies/eo-formats#
$schemas:
  - https://dfg-sos.github.io/ontologies/releases/eo-formats/1.1.0/eo-formats.owl
