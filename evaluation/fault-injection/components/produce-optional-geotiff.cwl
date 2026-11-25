# Test component of the fault injection (fault-injection/README.md). It does no real
# processing: it only declares the port and format that one injection case needs, and it
# runs with any CWL runner without a container.
cwlVersion: v1.2
class: CommandLineTool
label: EO Test Produce Optional GeoTIFF
doc: Declares an optional output eo:GeoTIFF that it never writes, so the runner passes null (X2).
baseCommand: [sh, -c]
arguments: ["true"]
inputs: []
outputs:
  geotiff:
    type: File?
    format: eo:GeoTIFF
    outputBinding:
      glob: "output.tif"
$namespaces:
  eo: https://dfg-sos.github.io/ontologies/eo-formats#
$schemas:
  - https://dfg-sos.github.io/ontologies/releases/eo-formats/1.1.0/eo-formats.owl
