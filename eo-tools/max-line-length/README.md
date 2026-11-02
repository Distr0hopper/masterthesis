# MaxLineLength

Proof-of-concept EO tool for the cross-domain case study (`docs/masterarbeit/case-study.md`): reads a vector file with one line per feature (e.g. `write-shapefile-lines` → one track per animal) and returns the length of the longest line in kilometres.

- Length is geodesic on the WGS84 ellipsoid (`pyproj.Geod`); other CRSs are reprojected to EPSG:4326 first.
- Lines with fewer than two points count as 0 km.
- Input `lines` is `format: eo:Vector` with `sos:expectedGeometryType: "LineString"`, so GeoPackage, Shapefile (optional `.shx/.dbf/.prj` secondary files), GeoJSON, … are accepted.
- Outputs: `maxLengthKm` (`double`), `longestFeature` (`string`, value of `idField` or the feature id), `result` (`result.json`).

The CWL is self-contained: the Python script is embedded via `InitialWorkDirRequirement` and the image is built from the embedded `dockerFile`, so the single `.cwl` file can be uploaded to the repository as is.

```bash
cwltool max-line-length.cwl job.yml
```

```yaml
# job.yml
lines:
  class: File
  path: moveapps-shapefile_lines.gpkg
  format: https://dfg-sos.github.io/ontologies/eo-formats#GeoPackage
idField: individual_name_deployment_id
```

On `input1.rds` → `write-shapefile-lines` this gives 14.809 km (`Paula white (deploy_id:1002816690)`), the same value as `sf::st_length(move2::mt_track_lines(...))` in R.
