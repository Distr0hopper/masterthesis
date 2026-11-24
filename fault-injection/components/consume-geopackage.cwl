# Test component of the fault injection (fault-injection/README.md). It does no real
# processing: it only declares the port and format that one injection case needs, and it
# runs with any CWL runner without a container.
cwlVersion: v1.2
class: CommandLineTool
label: EO Test Consume GeoPackage
doc: Counts the bytes of one input file declared as eo:GeoPackage and writes them to a report without a format.
baseCommand: [wc, -c]
inputs:
  geopackage:
    type: File
    format: eo:GeoPackage
    inputBinding:
      position: 1
stdout: report.txt
outputs:
  report:
    type: stdout
$namespaces:
  eo: https://dfg-sos.github.io/ontologies/eo-formats#
$schemas:
  - https://dfg-sos.github.io/ontologies/releases/eo-formats/1.1.0/eo-formats.owl
