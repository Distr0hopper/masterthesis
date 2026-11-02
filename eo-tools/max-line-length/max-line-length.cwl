cwlVersion: v1.2
class: CommandLineTool
$namespaces:
  eo: "https://dfg-sos.github.io/ontologies/eo-formats#"
  sos: "https://dfg-sos.github.io/ontologies/cwl#"
$schemas:
  - https://dfg-sos.github.io/ontologies/eo-formats.owl
doc: >-
  Longest line of a vector file in kilometres. Every feature is one line (e.g. one track per
  animal); its length is measured geodesically on the WGS84 ellipsoid, after reprojecting to
  EPSG:4326 if needed. Lines with fewer than two points count as 0 km.
requirements:
  InlineJavascriptRequirement: {}
  DockerRequirement:
    dockerFile: |
      FROM python:3.12-slim
      RUN pip install --no-cache-dir "pyogrio==0.13.0" "shapely==2.2.0" "pyproj==3.8.0"
    dockerImageId: max-line-length
  InitialWorkDirRequirement:
    listing:
      - entryname: max_line_length.py
        entry: |
          import json
          import sys

          import pyogrio
          import shapely
          from pyproj import CRS, Geod, Transformer

          path, id_field = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "")

          meta, fids, wkb, fields = pyogrio.raw.read(path, return_fids=True)
          # a LINESTRING with a single point is invalid WKB for GEOS - read it as None (0 km)
          geometries = shapely.from_wkb(wkb, on_invalid="ignore")

          crs = CRS.from_user_input(meta["crs"]) if meta["crs"] else CRS.from_epsg(4326)
          if not crs.is_geographic or crs.to_epsg() != 4326:
              to_wgs84 = Transformer.from_crs(crs, 4326, always_xy=True)
              geometries = shapely.transform(geometries, lambda xy: list(zip(*to_wgs84.transform(xy[:, 0], xy[:, 1]))))

          geod = Geod(ellps="WGS84")
          lengths_km = [geod.geometry_length(g) / 1000 if g is not None and not g.is_empty else 0.0 for g in geometries]
          if not lengths_km:
              sys.exit("input has no features")

          longest = max(range(len(lengths_km)), key=lengths_km.__getitem__)
          names = list(meta["fields"])
          feature = str(fields[names.index(id_field)][longest]) if id_field in names else str(fids[longest])

          json.dump(
              {"max_length_km": lengths_km[longest], "feature": feature, "feature_count": len(lengths_km)},
              open("result.json", "w"),
          )
          print(f"{len(lengths_km)} lines, longest: {feature} with {lengths_km[longest]:.3f} km")
baseCommand: [python, max_line_length.py]
inputs:
  lines:
    type: File
    format: eo:Vector
    sos:expectedGeometryType: "LineString"
    # only a Shapefile has these - optional, so a GeoPackage or GeoJSON goes through as is
    secondaryFiles:
      - pattern: ^.shx
        required: false
      - pattern: ^.dbf
        required: false
      - pattern: ^.prj
        required: false
    doc: Vector file with one line per feature (LineString or MultiLineString)
    inputBinding:
      position: 1
  idField:
    type: string?
    doc: Attribute that names the longest feature in the result. The feature id is used when omitted or not found
    inputBinding:
      position: 2
outputs:
  maxLengthKm:
    type: double
    doc: Length of the longest line in kilometres (geodesic, WGS84)
    outputBinding:
      glob: result.json
      loadContents: true
      outputEval: $(JSON.parse(self[0].contents).max_length_km)
  longestFeature:
    type: string
    doc: idField value (or feature id) of the longest line
    outputBinding:
      glob: result.json
      loadContents: true
      outputEval: $(JSON.parse(self[0].contents).feature)
  result:
    type: File
    doc: All of the above as JSON, plus the number of lines read
    outputBinding:
      glob: result.json
