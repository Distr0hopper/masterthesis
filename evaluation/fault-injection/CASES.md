# Case plan of the fault injection

One case per row of the error catalog (`tab:error-catalog`, Section 4.8 of the thesis), plus cases outside the catalog. The columns **System expected** and **cwltool expected** are fixed **before** the injection. The result is added afterwards. If it deviates, that is a finding, not a reason to adjust the expectation afterwards.

**Final run (2026-11-24):** code repository `50b3b21`, local (Docker Compose, backend with 8 workers), data set of the stress test (`dataset-2026-11-19.dump`), cwltool 3.3.20261106131234. Ontology: under the mutable URL, version 1.2.0 was published (SHA-256 `1447b444…`); its `subClassOf` hierarchy is identical to 1.1.0, which the test components point to. L9 in a second run with `UNPUBLISH_WINDOW_SECONDS=30`, then back to 86400. Results in `results/fault-injection-2026-11-24.zip`. ✅ = as expected, ❌ = deviation from the expectation (reported, not adjusted afterwards).

All cases go through the API, not the user interface. The user interface prevents some faults by itself, but the injection tests the binding check in the backend.

**Moments** as in the catalog: *connect* (drawing an edge, in the builder through `POST /compatibility`), *sync* (the canvas becomes a workflow, `POST /workflow-drafts/{id}/sync`), *export* (`GET …/export`), *assign* (a step gets a component, `PATCH /workflows/steps/{id}`), *upload*/*import* (`POST /tools`, `POST /workflows`), *publish*/*withdraw*/*rename*/*delete*. **Reaction:** *block*, *mark*, *warn*. **cwltool:** *validate* (`cwltool --validate` refuses), *run* (only the run fails), *–* (not at all), *n/a* (no counterpart in CWL).

Components from `components/`, short form without "EO Test". **A** is the account `fault-injection@example.org`, **B** a second account `fault-injection-b@example.org`.

## Port (RQ3, RQ4)

Edges between the test components, one draft with two nodes per case.

| ID | Catalog row | Construction | System expected | cwltool expected | Final run result |
| --- | --- | --- | --- | --- | --- |
| P1 | `File` to `File[]` | Produce GeoTIFF List → Consume Raster | connect, sync, export: block | validate | ✅ connect *incompatible*, export/sync 400 · cwltool: validate refuses ✅ |
| P2 | formats neither identical nor in a subclass relation | Produce GeoTIFF → Consume Shapefile | connect, sync, export: block | run | ✅ connect *incompatible*, 400 · cwltool: valid, run fails ✅ |
| P3 | the same, wrong direction | Produce Vector → Consume GeoPackage | connect, sync, export: block | run | ✅ connect *incompatible*, 400 · cwltool: valid, run fails ✅ |
| P4 | *unverified*: format missing | Produce GeoJSON → Consume Any | connect: mark; export: warn | – | ✅ *unverified* (format missing), warning, export 200 · cwltool: runs ✅ |
| P4b | *unverified*: format missing on the output side, added after the final run (2026-12-11), see below | Produce Any → Consume Raster | connect: mark; export: warn | run (cwltool rejects a file without a format at an input that declares one) | ✅ *unverified* (`missing-output-format`), warning, export 200 · cwltool: valid, run fails after the first step ("File has no 'format' defined"), the reference workflow too. Run `results/20261211-115149`. A rule rating it *incompatible* was tried on 2026-12-11 (`results/20261211-120452`) and **taken back** on 2026-12-12, see below. Rerun of the group Port after taking it back (`results/20261212-093320`): P4b *unverified* (`missing-output-format`, whose message now says that cwltool rejects such a file), warning, export 200, run fails; all other cases of the group as in the final run |
| P5 | *unverified*: other ontology | Produce GeoJSON → Consume BAM | connect: mark; export: warn | run | ✅ *unverified* (other ontology), warning, export 200 · cwltool: run fails, exported too ✅ |
| P6 | *unverified*: Format Service does not answer | Produce GeoTIFF → Consume GeoPackage, Format Service stopped. A pair no other case asks: the backend keeps answers per process without expiry | connect: mark; export: warn | run | ✅ *unverified* (`not-checked`), warning, export 200 · cwltool: run fails ✅ |
| P7 | assigned component does not fit the step | import the workflow Produce GeoTIFF → Consume Raster, assign Produce Shapefile Named GeoTIFF to the first step (same port name `geotiff`, format Shapefile) | assign: block | n/a | ✅ 409 "Shapefile cannot feed GeoTIFF" |
| P7b | the same, port missing | assign Produce Vector to the same step (its port is called `vector`) | assign: block | n/a | ✅ 409 "output 'geotiff' does not exist" |
| P7c | counter-check | assign Produce GeoTIFF to the same step again | assign: allowed | n/a | ✅ 200 (step *suggested* afterwards) |
| P0a | counter-check: identical | Produce GeoJSON → Consume GeoJSON | *compatible*, no finding | – | ✅ *compatible*, runs, exported too |
| P0b | counter-check: subclass across two levels | Produce COG → Consume Raster | *compatible*, no finding | – | ✅ *compatible*, runs, exported too |

P4b was added on 2026-12-11, after the final run: while writing the Background of the thesis, reading `cwl_utils/file_formats.py` (`check_format`) showed that cwltool rejects a file without a format at an input that declares one. P4 had tested a missing format only on the input side. The expectation above was fixed before P4b ran. P4b ran alone against the running local instance with the test component `produce-any` uploaded on top of the existing data set (`seed_components.py --only produce-any`), with the same cwltool version as the final run. The warning at export is the generic one for *unverified* connections and does not say that the run will fail. The reference workflow fails as well, since no correct hand-written version exists without changing one of the two tools. On 2026-12-11 the rule was changed to *incompatible*, since cwltool rejects the file in every run. On 2026-12-12 it was taken back: whether the file carries a format is only known at run time (a nested workflow can lose a format in its description while the file keeps it, a tool can set an output format by expression), and the CWL specification leaves a file without a format to the runner, so other runners may check its content. Rejecting the connection would make the behaviour of one runner a rule of the system and reject connections that run. The connection stays *unverified*, and its message now names the cwltool behaviour. P4b is reported in the thesis as a limit of the check (`backend-python/docs/port-compatibility.md`).

P0a and P0b are not faults but counter-checks: without them, a system that blocks everything could not be told apart from a correct one.

## Canvas (RQ4)

Write the canvas JSON directly through `PUT /workflow-drafts/{id}`, then query validation, sync and export.

| ID | Catalog row | Construction | System expected | cwltool expected | Final run result |
| --- | --- | --- | --- | --- | --- |
| C1 | the canvas is empty | draft without nodes | sync, export: block | validate (workflow without steps) | ✅ `no-nodes`, 400 · cwltool: **valid, runs** ❌ (an empty workflow is valid CWL) |
| C2 | cycle between steps | two Pass GeoTIFF nodes, edges in both directions | sync, export: block | validate or run (to be checked) | ✅ `cycle`, 400 · cwltool: validate refuses |
| C3a | node without component | node without `componentId` | sync, export: block | n/a | ✅ `unresolved-component`, 400 |
| C3b | component deleted | node on an own draft component that is deleted afterwards | sync, export: block | n/a | ✅ `missing-component`, 400 |
| C3c | component not visible | node on a draft component of B | sync, export: block | n/a | ✅ as C3b, reveals nothing about the foreign draft |
| C4 | edge not from an existing data output to an existing data input | edge to a port name that does not exist | connect, sync, export: block | validate | ✅ connect *incompatible* ("Unknown port"), 400 · cwltool: **warning only, runs** ❌, the edge is silently ignored |
| C5 | more than one edge into one input | Produce GeoTIFF and Produce COG → Consume Raster | connect, sync, export: block | validate | ✅ `shared-input`, 400 · cwltool: validate refuses ✅ |
| C6a | name empty or the default name | draft name `untitled-workflow` | sync: block; export: warn | – | ✅ export 200 with warning, sync 400 |
| C6b | the same | draft name of blanks only | sync: block; export: warn | – | ✅ as C6a |
| C6c | the same | draft name empty (`""`). Expectation added afterwards (2026-11-24), because only while building it turned out that saving already checks | save: block (422) | – | ✅ 422 on saving |
| C7 | data input not connected | a single node Consume Raster | export: warn | – (becomes a workflow input) | ✅ warning, job file asks for `raster` · cwltool: runs, exported too ✅ |
| C8 | node connected to no other | P0a plus an additional, unconnected Produce Vector | export: warn | – | ✅ `disconnected-node`, warning · runs |

## Component graph (RQ4)

| ID | Catalog row | Construction | System expected | cwltool expected | Final run result |
| --- | --- | --- | --- | --- | --- |
| G1a | workflow would run itself through nesting | sync: save W1 (P0a), save W2 with W1 as a node, then W2 as a node in W1's draft and sync again | sync: block | validate or run (to be checked) | ✅ sync 409 "would contain itself". Export 200 (finite: W1 → W2 → older W1, runs) · cwltool, real recursion: validate refuses |
| G1b | the same | assign: imported workflow Wi, W3 with Wi as a node, then assign W3 to a step of Wi. Through an imported workflow, because steps of a builder workflow cannot be assigned | assign: block | as G1a | ✅ 409 |
| G1c | the same | import: a new version of Wi whose step reuses W3 | import: block | as G1a | ✅ 409 |

## Ingestion (RQ4)

| ID | Catalog row | Construction | System expected | cwltool expected | Final run result |
| --- | --- | --- | --- | --- | --- |
| I1a | `class` does not match the ingestion path | upload a workflow through `POST /tools`. The workflow is valid CWL on its own (tool inline), so that only the `class` is wrong | upload: block | n/a | ✅ 400 "a Workflow is not a tool" (workflow itself valid) |
| I1b | the same | import a tool through `POST /workflows` | import: block | n/a | ✅ 400, already in the preview |
| I2 | not valid CWL, e.g. mismatching types of two connected ports | import a workflow CWL in which a `File[]` output feeds a `File` input | upload, import: block | validate | ✅ 400, already in the preview · cwltool: validate refuses ✅ |
| I3 | a file the CWL refers to is missing from the archive | import a workflow ZIP without the referenced tool file | import: block | validate | ✅ the preview lists the missing file, import 400 · cwltool: validate refuses ✅ |

The ingestion path *package* is covered by the RQ1 evaluation (146 and 135 repositories). It needs a GitHub repository and is not injected here.

## Status lifecycle (RQ2)

Sequences of commands (`POST /components/{id}/commands`), partly with account B. The cwltool column is *n/a* throughout: CWL has no lifecycle.

| ID | Catalog row | Construction | System expected | Final run result |
| --- | --- | --- | --- | --- |
| L1a | assigned component is another user's draft or deprecated | A imports a workflow, assigns a draft component of B to a step | assign: block (as "not found", its existence stays private) | ✅ 404 (not found) |
| L1b | the same | assign a deprecated version to the same step | assign: block | ✅ 409 "is deprecated" |
| L2 | a step of a public workflow gets another component | public workflow of A, assign the step again | assign: block | ✅ 409 |
| L3 | the version has no domain | create a workflow by sync (a sync sets no domain), PUBLISH. Counter-check: set a domain, PUBLISH works | publish: block | ✅ 409, counter-check with domain 200 |
| L4 | a lineage with a public version is renamed | publish a workflow, rename the draft, sync | rename: block | ✅ 409 |
| L5a | a step is *suggested* or *unmatched*, also nested | imported workflow, assign a step again (→ *suggested*), PUBLISH without confirming. An import with reused components is *confirmed* at once | publish: block | ✅ 400 |
| L5b | the same | clear the step's binding (→ *unmatched*), PUBLISH | publish: block | ✅ 400 |
| L5c | the same, nested | builder workflow with the workflow from L5a as a node, PUBLISH with `publishComponents` | publish: block | ✅ 400 |
| L6a | workflow runs another user's draft, at any depth | B publishes a component, A builds a workflow with it (draft), B withdraws it within the window (allowed, A's workflow is only a draft). A: PUBLISH. A cannot assign a foreign draft directly (L1a, C3c) | publish: block | ✅ 409 |
| L6b | the same, nested | builder workflow with the workflow from L6a as a node, PUBLISH with `publishComponents` | publish: block | ✅ 409 |
| L7 | a workflow that becomes public runs a deprecated version | deprecate a component, PUBLISH a workflow with it | publish: block | ✅ 409 |
| L8a | a newer version of the lineage is already published | tool v1 and v2 as drafts, PUBLISH v2, then PUBLISH v1 | publish: block | ✅ 409 |
| L8b | the same | PUBLISH v1, PUBLISH v2 (this deprecates v1), then UNDEPRECATE v1 | undeprecate: block | ✅ 409 (v1 was *deprecated* by v2) |
| L9 | the window has expired | publish, UNPUBLISH after expiry. Counter-check: UNPUBLISH within the window works. Needs a small `UNPUBLISH_WINDOW_SECONDS` (e.g. 30) on the test instance and `inject.py --window 30` | withdraw: block | ✅ 409 after 35 s, counter-check within the window 200 (30 s window) |
| L10 | the version is deprecated | DEPRECATE, then UNPUBLISH | withdraw: block | ✅ 409 |
| L11 | a public workflow runs the version and cannot be withdrawn with it | B publishes a workflow with a public component of A, A withdraws it (UNPUBLISH), also with `unpublishParents` (applies to one's own workflows only) | withdraw: block | ✅ 409, also with `unpublishParents` |
| L12 | the version is not a draft | delete a public version (`DELETE /components/{id}`) | delete: block | ✅ 409 |

## Outside the catalog

Where the candidates come from: the CWL specification and `cwltool` (everything `--validate` refuses in a workflow), the thesis' own history (changelog, RQ1 evaluation), and the generator (every field it writes). Outcome per case: the system catches it (extend the catalog), the system lets it through and `cwltool --validate` refuses (**gap**), or only the run fails (limit of checking while composing).

| ID | Case | Source | Construction | System expected | cwltool expected | Final run result |
| --- | --- | --- | --- | --- | --- | --- |
| X1 | output `string` to input `int` | CWL specification | test components with non-data ports, edge on the canvas | open: per 4.6 the check applies to data ports only | validate | system catches it: *incompatible* ("string cannot feed int") · cwltool: validate refuses |
| X2 | output `File?` to required input `File` | CWL specification | producer with an optional output | open | validate (warning) or run | system lets it through, no warning · cwltool: warning only, run fails → **limit** |
| X3 | the same component twice on the canvas | generator (step ids) | Produce GeoTIFF twice → one Consume Raster each | no collision of the step ids | – | ✅ step ids `…_geotiff`, `…_geotiff_2`, runs |
| X4 | port or setting name with a dot or hyphen | own history (`loc.err`, RQ1) | test component with port `loc.err` | valid ids and `source` references | – | ✅ port name `loc.err` kept, runs |
| X5 | required input without default, not connected | generator, job file | consumer with an additional `int` input without default | becomes a workflow input and is in the job file | run, if not filled in | ✅ workflow input, job file `threshold: null` ("required"), runs when filled in. No canvas warning |
| X6 | nested workflow | generator (`requirements`) | export W2 from G1 | `SubworkflowFeatureRequirement` set | validate, if it is missing | ✅ `SubworkflowFeatureRequirement` set, runs |
| X7 | components with different `cwlVersion` | CWL specification | connect a test component in v1.0 with one in v1.2 | open | – (cwltool upgrades v1.0) | ✅ v1.0 and v1.2 in the archive, runs |
| X8 | output of type `stdout` as an output of the workflow | generator | any consumer, e.g. export P0a | becomes `File` in the workflow | validate, if taken over wrongly | ✅ becomes `type: File`, runs |
| X9a | input with `secondaryFiles` | CWL specification | consumer with `secondaryFiles: [.aux.xml]`, unconnected | the side file becomes part of the workflow input | run, if it is missing | ✅ (after the fix) `secondaryFiles` on the workflow input, runs. Before: run failed |
| X9b | the same, fed by a producer without side file | CWL specification | Produce GeoTIFF → consumer with `secondaryFiles` | open | run | system lets it through, no warning · cwltool: run fails → **limit** |
| X10 | tool with a JavaScript expression (`InlineJavascriptRequirement`, `$(… .trim())`) | **not planned**, found while building X1 (2026-11-24) | upload through `POST /tools` | no expectation beforehand | – (valid) | ✅ (after the fix) upload 201. Before: 400, no Node.js in the backend |

Test components, procedure and prerequisites of the test instance (two accounts, short window for L9, Format Service for P6, fresh data set): `README.md`.
