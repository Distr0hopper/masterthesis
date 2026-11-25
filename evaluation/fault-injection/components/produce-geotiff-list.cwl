# Test component of the fault injection (fault-injection/README.md). It does no real
# processing: it only declares the port and format that one injection case needs, and it
# runs with any CWL runner without a container.
cwlVersion: v1.2
class: CommandLineTool
label: EO Test Produce GeoTIFF List
doc: Produces a list of placeholder files declared as eo:GeoTIFF and has no input.
baseCommand: [sh, -c]
arguments: ["echo placeholder > tile_1.tif && echo placeholder > tile_2.tif"]
inputs: []
outputs:
  geotiffs:
    type: File[]
    format: eo:GeoTIFF
    outputBinding:
      glob: "tile_*.tif"
$namespaces:
  eo: https://dfg-sos.github.io/ontologies/eo-formats#
$schemas:
  - https://dfg-sos.github.io/ontologies/releases/eo-formats/1.1.0/eo-formats.owl
