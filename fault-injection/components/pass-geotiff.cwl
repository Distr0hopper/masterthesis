# Test component of the fault injection (fault-injection/README.md). It does no real
# processing: it only declares the port and format that one injection case needs, and it
# runs with any CWL runner without a container.
cwlVersion: v1.2
class: CommandLineTool
label: EO Test Pass GeoTIFF
doc: Copies one input file declared as eo:GeoTIFF to an output declared as eo:GeoTIFF, so two of it can form a cycle.
baseCommand: [cp]
arguments: [{valueFrom: output.tif, position: 2}]
inputs:
  geotiff:
    type: File
    format: eo:GeoTIFF
    inputBinding:
      position: 1
outputs:
  passed:
    type: File
    format: eo:GeoTIFF
    outputBinding:
      glob: "output.tif"
$namespaces:
  eo: https://dfg-sos.github.io/ontologies/eo-formats#
$schemas:
  - https://dfg-sos.github.io/ontologies/releases/eo-formats/1.1.0/eo-formats.owl
