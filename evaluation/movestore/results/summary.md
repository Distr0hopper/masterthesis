# Evaluation of the MoveApps CWL packager on github.com/movestore

- date: 2026-11-27 10:17 UTC
- packager commit: `c2f86e8`
- default image: `ghcr.io/distr0hopper/moveapps-r-base:r4.5.1-3@sha256:fabf5d09b72be2e890f840c4a2921c6ecf75dc5045f7d2882e13b3936002fe48`
- cwltool: `3.3.20261106131234`
- docker: `29.1.2`
- build platform: `linux/amd64`
- build cache: `off`
- test input: `input1.rds`
- timeouts: `build 3600 s, run 1800 s`
- jobs: `1`

## Repositories

| Category | Repositories | of which archived | of which forks |
| --- | ---: | ---: | ---: |
| r_function_app | 91 | 7 | 1 |
| r_shiny_app | 25 | 4 | 1 |
| python_app | 6 | 0 | 1 |
| template | 4 | 0 | 0 |
| no_app | 11 | 1 | 0 |
| **total** | **137** | | |

## Funnel (R function apps)

Of the 91 R function apps, archived repositories (7) and forks (1, not archived) are out of scope.

| Stage | Apps | Share |
| --- | ---: | ---: |
| in scope | 83 | 100.0 % |
| packaged (CWL generated) | 73 | 88.0 % |
| image built | 66 | 79.5 % |
| ran successfully | 28 | 33.7 % |

## Final status

A file for a USER_FILE/LOCAL_FILE setting cannot be passed in: these apps run without
one (null, as without an upload); only files the repository bundles through
appspec.json providedAppFiles are in the image.

| Status | Apps | with file settings | with a setting without default |
| --- | ---: | ---: | ---: |
| package_failed | 10 | 0 | 0 |
| build_failed | 7 | 0 | 3 |
| build_timeout | 0 | 0 | 0 |
| run_failed | 38 | 3 | 14 |
| run_timeout | 0 | 0 | 0 |
| success | 28 | 3 | 19 |

## Times

Seconds per stage over the R function apps that reached it (a failed stage counts too).

| Stage | n | Median | P25 | P75 | Max | Total (min) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| package | 83 | 1.8 | 1.6 | 1.9 | 2.5 | 2.4 |
| build | 73 | 7.6 | 5.3 | 9.6 | 20.5 | 10.1 |
| run | 66 | 5.8 | 4.3 | 6.3 | 508.7 | 17.7 |
| run, successful apps | 28 | 6.0 | 4.1 | 9.2 | 96.1 | 5.8 |

## Failures by cause

The cause follows from the error by the rules in CAUSE_RULES of evaluate_movestore.py.

| Status | Cause | Apps | Repositories |
| --- | --- | ---: | --- |
| package_failed | appspec.json is not valid JSON | 9 | Add_Elevation, cloud-provider-download, Daily-Rest-Sites, KML-output, move2TOtelemetry, moveStack2telemetry, Speed-Direction-Plots, Split-by-Time-Interval, stopovers |
| package_failed | providedAppFiles names a path that is not in the repository | 1 | Y2Y_road_interaction |
| build_failed | an R package the app declares cannot be installed | 7 | animation-moveVis, Movebank-Loc-move2, Movebank_NonLoc, multistudy_movebank_locations, Nest-Detection, Nest-Use-Radius, RoostSites |
| run_failed | RFunction.R does not parse | 1 | group_proximity |
| run_failed | calls the move (moveStack) API on the move2 input | 12 | DirectionOfMovement, Distance_BetweenLocations, Filter-by-IdData, Filter-last-x-days, FilterData-by-IndivTime, FilterData-bySpace, LDA_carcass_spec, moveStack-to-move2_loc, Natural_Earth_Annotation, poc-lage-files, TimeLag_BetweenLocations, TurningAngles_BetweenLocations |
| run_failed | loads an R package that is not installed (not declared in appspec.json) | 2 | CTMM_Type_Example, Y2Y-Road-Interaction-BaBA |
| run_failed | calls getAppFilePath(), which the moveapps SDK of the image does not export | 1 | blank_R_template |
| run_failed | needs internet access | 1 | OSM-Data |
| run_failed | needs Movebank credentials | 1 | movebank-download |
| run_failed | a setting without default is null | 4 | Daily-Proportions, DistanceMoved, Filter-Unrealistic-Values, Mortality_by_Activity_Sensor |
| run_failed | file setting: no file passed in | 1 | Upload-File-from-Local |
| run_failed | RFunction.R defines no rFunction | 1 | link-r-python |
| run_failed | probably expects a ctmm telemetry object (by repository name) | 9 | ColoringLocationsAnnotateCtmm, ctmm_akde, ctmm_akdepop, ctmm_modelselection, ctmm_occurrence, ctmm_overlap, ctmm_speeddistance, telemetry2moveStack, telemetryTOmove2 |
| run_failed | other | 5 | Add_Corine_Landcover2018, dynBrownianBridge, Filter-last-x-locations, Flight-Speed-Estimation, SegmentData-bySpeed |

## Failures

- **Add_Corine_Landcover2018** (run_failed, other): `` Error in methods::as(x, "SpatRaster"): no method or default for coercing “NULL” to “SpatRaster” ``
- **Add_Elevation** (package_failed, appspec.json is not valid JSON): `` NotAMoveAppsRepoError: movestore/Add_Elevation is not a valid MoveApps R app: Expecting value: line 24 column 3 (char 1852) ``
- **animation-moveVis** (build_failed, an R package the app declares cannot be installed): `` Error: R packages could not be installed: moveVis ``
- **blank_R_template** (run_failed, calls getAppFilePath(), which the moveapps SDK of the image does not export) [file settings: yourLocalFileSettingId (LOCAL_FILE)]: `` Error in getAppFilePath("yourLocalFileSettingId"): could not find function "getAppFilePath" ``
- **cloud-provider-download** (package_failed, appspec.json is not valid JSON): `` NotAMoveAppsRepoError: movestore/cloud-provider-download is not a valid MoveApps R app: Expecting value: line 107 column 3 (char 3670) ``
- **ColoringLocationsAnnotateCtmm** (run_failed, probably expects a ctmm telemetry object (by repository name)): `` Error in ind@info: no applicable method for `@` applied to an object of class "integer64" ``
- **ctmm_akde** (run_failed, probably expects a ctmm telemetry object (by repository name)): `` Error in if (length(TEST) && TEST) {: missing value where TRUE/FALSE needed ``
- **ctmm_akdepop** (run_failed, probably expects a ctmm telemetry object (by repository name)): `` Error in x[[i]]$DOF: $ operator is invalid for atomic vectors ``
- **ctmm_modelselection** (run_failed, probably expects a ctmm telemetry object (by repository name)): `` Error in `map()`: ``
- **ctmm_occurrence** (run_failed, probably expects a ctmm telemetry object (by repository name)): `` Error in CTMM[[1]]$axes: $ operator is invalid for atomic vectors ``
- **ctmm_overlap** (run_failed, probably expects a ctmm telemetry object (by repository name)): `` Error in overlap(data[[2]], method = method): integer object class not supported by overlap. ``
- **ctmm_speeddistance** (run_failed, probably expects a ctmm telemetry object (by repository name)): `` Error in `map()`: ``
- **CTMM_Type_Example** (run_failed, loads an R package that is not installed (not declared in appspec.json)): `` Error in library("suncalc") : there is no package called ‘suncalc’ ``
- **Daily-Proportions** (run_failed, a setting without default is null): `` Error in if (variab %in% names(data)) {: argument is of length zero ``
- **Daily-Rest-Sites** (package_failed, appspec.json is not valid JSON): `` NotAMoveAppsRepoError: movestore/Daily-Rest-Sites is not a valid MoveApps R app: Expecting ',' delimiter: line 103 column 5 (char 3222) ``
- **DirectionOfMovement** (run_failed, calls the move (moveStack) API on the move2 input): `` Error: unable to find an inherited method for function ‘angle’ for signature ‘x = "move2"’ ``
- **Distance_BetweenLocations** (run_failed, calls the move (moveStack) API on the move2 input): `` Error: unable to find an inherited method for function ‘distance’ for signature ‘x = "move2", y = "missing"’ ``
- **DistanceMoved** (run_failed, a setting without default is null): `` Error: Please select an option in the setting 'Distance to be calculated' ``
- **dynBrownianBridge** (run_failed, other): `` Error in validityMethod(as(object, superClass)): The used raster is not a UD (sum unequal to 1), sum is: NaN One possible cause is loss of accuracy due to writing raster to disk with dataType FLT4S th ``
- **Filter-by-IdData** (run_failed, calls the move (moveStack) API on the move2 input): `` Error: unable to find an inherited method for function ‘idData’ for signature ‘x = "move2"’ ``
- **Filter-last-x-days** (run_failed, calls the move (moveStack) API on the move2 input): `` Error: unable to find an inherited method for function ‘timestamps’ for signature ‘this = "move2"’ ``
- **Filter-last-x-locations** (run_failed, other): `` Error in split.data.frame(data): argument "f" is missing, with no default ``
- **Filter-Unrealistic-Values** (run_failed, a setting without default is null): `` Error in if (variab %in% names(data)) {: argument is of length zero ``
- **FilterData-by-IndivTime** (run_failed, calls the move (moveStack) API on the move2 input): `` Error: unable to find an inherited method for function ‘namesIndiv’ for signature ‘obj = "move2"’ ``
- **FilterData-bySpace** (run_failed, calls the move (moveStack) API on the move2 input): `` Error: unable to find an inherited method for function ‘extent’ for signature ‘x = "move2"’ ``
- **Flight-Speed-Estimation** (run_failed, other): `` Error in split.data.frame(data): argument "f" is missing, with no default ``
- **group_proximity** (run_failed, RFunction.R does not parse) [file settings: auxiliary-file-a (USER_FILE)]: `` Error in source("/home/moveapps/co-pilot-r/RFunction.R") :  ``
- **KML-output** (package_failed, appspec.json is not valid JSON): `` NotAMoveAppsRepoError: movestore/KML-output is not a valid MoveApps R app: Expecting value: line 71 column 16 (char 1708) ``
- **LDA_carcass_spec** (run_failed, calls the move (moveStack) API on the move2 input): `` Error in data@timestamps: no applicable method for `@` applied to an object of class "move2" ``
- **link-r-python** (run_failed, RFunction.R defines no rFunction): `` Error in runMoveAppsApp(): object 'rFunction' not found ``
- **Mortality_by_Activity_Sensor** (run_failed, a setting without default is null): `` Error in as.difftime(time_itv, format = "%X", units = time_unit): 'tim' is not character or numeric ``
- **move2TOtelemetry** (package_failed, appspec.json is not valid JSON): `` NotAMoveAppsRepoError: movestore/move2TOtelemetry is not a valid MoveApps R app: Expecting property name enclosed in double quotes: line 9 column 7 (char 113) ``
- **movebank-download** (run_failed, needs Movebank credentials): `` Error in (function (cond) : error in evaluating the argument 'username' in selecting a method for function 'movebankLogin': argument "username" is missing, with no default ``
- **Movebank-Loc-move2** (build_failed, an R package the app declares cannot be installed): `` Error: R packages could not be installed: keyring ``
- **Movebank_NonLoc** (build_failed, an R package the app declares cannot be installed): `` Error: R packages could not be installed: keyring ``
- **moveStack-to-move2_loc** (run_failed, calls the move (moveStack) API on the move2 input): `` Error: unable to find an inherited method for function ‘timestamps’ for signature ‘this = "move2"’ ``
- **moveStack2telemetry** (package_failed, appspec.json is not valid JSON): `` NotAMoveAppsRepoError: movestore/moveStack2telemetry is not a valid MoveApps R app: Expecting property name enclosed in double quotes: line 8 column 7 (char 92) ``
- **multistudy_movebank_locations** (build_failed, an R package the app declares cannot be installed): `` Error: R packages could not be installed: keyring ``
- **Natural_Earth_Annotation** (run_failed, calls the move (moveStack) API on the move2 input): `` Error in data@timestamps: no applicable method for `@` applied to an object of class "move2" ``
- **Nest-Detection** (build_failed, an R package the app declares cannot be installed): `` Error: R packages could not be installed: nestR ``
- **Nest-Use-Radius** (build_failed, an R package the app declares cannot be installed): `` Error: R packages could not be installed: rgeos ``
- **OSM-Data** (run_failed, needs internet access): `` Error: Overpass query unavailable without internet ``
- **poc-lage-files** (run_failed, calls the move (moveStack) API on the move2 input): `` Error in data@timestamps: no applicable method for `@` applied to an object of class "move2" ``
- **RoostSites** (build_failed, an R package the app declares cannot be installed): `` Error: R packages could not be installed: maptools ``
- **SegmentData-bySpeed** (run_failed, other): `` Error in (function (data, speedoption = "step", thrspeed = NULL, direc = "above") : object 'data.split' not found ``
- **Speed-Direction-Plots** (package_failed, appspec.json is not valid JSON): `` NotAMoveAppsRepoError: movestore/Speed-Direction-Plots is not a valid MoveApps R app: Expecting value: line 33 column 5 (char 468) ``
- **Split-by-Time-Interval** (package_failed, appspec.json is not valid JSON): `` NotAMoveAppsRepoError: movestore/Split-by-Time-Interval is not a valid MoveApps R app: Expecting property name enclosed in double quotes: line 40 column 7 (char 945) ``
- **stopovers** (package_failed, appspec.json is not valid JSON): `` NotAMoveAppsRepoError: movestore/stopovers is not a valid MoveApps R app: Expecting value: line 70 column 16 (char 2016) ``
- **telemetry2moveStack** (run_failed, probably expects a ctmm telemetry object (by repository name)): `` Error in h(simpleError(msg, call)): error in evaluating the argument 'x' in selecting a method for function 'moveStack': error in evaluating the argument 'x' in selecting a method for function 'move': ``
- **telemetryTOmove2** (run_failed, probably expects a ctmm telemetry object (by repository name)): `` Error in getClass(class(object)): “units” is not a defined class ``
- **TimeLag_BetweenLocations** (run_failed, calls the move (moveStack) API on the move2 input): `` Error: unable to find an inherited method for function ‘timeLag’ for signature ‘x = "move2"’ ``
- **TurningAngles_BetweenLocations** (run_failed, calls the move (moveStack) API on the move2 input): `` Error: unable to find an inherited method for function ‘turnAngleGc’ for signature ‘x = "move2"’ ``
- **Upload-File-from-Local** (run_failed, file setting: no file passed in) [file settings: File_ID (USER_FILE)]: `` Error in strsplit(fileName, "[.]"): non-character argument ``
- **Y2Y-Road-Interaction-BaBA** (run_failed, loads an R package that is not installed (not declared in appspec.json)): `` Error in library("BaBA") : there is no package called ‘BaBA’ ``
- **Y2Y_road_interaction** (package_failed, providedAppFiles names a path that is not in the repository): `` NotAMoveAppsRepoError: movestore/Y2Y_road_interaction is not a valid MoveApps R app: providedAppFiles of setting 'road_files' names 'provided-app-files/road_files/', which is not in the repository ``
