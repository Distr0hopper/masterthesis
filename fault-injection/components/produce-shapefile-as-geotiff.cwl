# Test component of the fault injection (fault-injection/README.md). It does no real
# processing: it only declares the port and format that one injection case needs, and it
# runs with any CWL runner without a container.
cwlVersion: v1.2
class: CommandLineTool
label: EO Test Produce Shapefile Named GeoTIFF
doc: Produces one placeholder file declared as eo:Shapefile on an output named like the one of Produce GeoTIFF, so it can replace it in a step.
baseCommand: [sh, -c]
arguments: ["echo placeholder > output.shp"]
inputs: []
outputs:
  geotiff:
    type: File
    format: eo:Shapefile
    outputBinding:
      glob: "output.shp"
$namespaces:
  eo: https://dfg-sos.github.io/ontologies/eo-formats#
$schemas:
  - https://dfg-sos.github.io/ontologies/releases/eo-formats/1.1.0/eo-formats.owl
