# Port Compatibility Check

How the backend decides whether an output port of one CWL component may feed an input port of another, and how the same pieces rank the component palette in the workflow builder.

## Three possible outcomes

| Status | Meaning | Builder behaviour |
|---|---|---|
| `compatible` | The file types fit, and the formats are identical or the format service confirmed them. | Edge is drawn normally. |
| `unverified` | The file types fit, but the formats can't be checked. | Edge is allowed, but drawn dashed amber with the reason. |
| `incompatible` | The file types don't fit, or the format service rejected the formats. | Connection is blocked, with the message as a toast. |

## Checking one connection

The rules in `app/domain/compatibility` are pure functions: they never call the format service themselves. `CompatibilityService` therefore works in two phases:

1. **Collect the questions and get the answers.** A *question* is a `FormatPair`: "in ontology Z, may a file of format X (the output) be used where format Y (the input) is expected?". The *answer* is `true`/`false` from the SOS File Format Service, or nothing if the service can't be reached.
2. **Decide.** It runs the rules, handing them the answers as a plain lookup (`answers.get`).

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant FE as Builder (frontend)
    participant API as POST /compatibility
    participant S as CompatibilityService
    participant DB as Postgres
    participant R as Pure rules
    participant FS as SOS File Format Service

    U->>FE: draws edge Producer.geotiff to Consumer.raster
    FE->>API: connections = [source component + port, target component + port]
    API->>S: check_connections(connections, user)
    S->>DB: find_by_ids(component ids)
    DB-->>S: components with parameters
    Note over S: _ports_for - look up both ports.<br/>Unknown component or port is incompatible, done.
    S->>R: format_pair_for(source, target)
    R-->>S: FormatPair(GeoTIFF to Raster, EO formats) or None
    Note over S: _questions_for - the set of distinct questions
    loop answer_formats - each distinct question, one at a time
        alt answer in _cache
            S->>S: _check returns the cached true / false
        else not cached
            S->>FS: POST /api/v1/compatibility
            FS-->>S: compatible true / false, or an error
            S->>S: keep definite answers in _cache
        end
    end
    S->>R: check_ports(source, target, answers.get)
    R-->>S: PortCheck(status, reason, message)
    S-->>API: one PortCheck per connection, in request order
    API-->>FE: results = [status, reason, message]
    FE-->>U: edge drawn (dashed amber if unverified), or blocked with the message
```

- A request carries a **list** of connections, so a restored canvas is checked in one call. Drawing a single edge sends a list of one.
- The questions are a **set**: five edges that all ask "GeoTIFF → raster?" produce one question.
- `_cache` lasts for the whole backend process. A format's place in an ontology doesn't change, so an answer stays valid. Only definite answers are stored, so a failed call is retried next time.
- Questions are asked one at a time on purpose. The format service caches a parsed ontology only once its first request completes, so parallel first requests would each download it again.
- Every `ontology_url` comes from a stored component (`Port.of`), never from the request, so the format service is only ever asked about ontologies that components here use.

## The decision order in `check_ports`

The steps run top to bottom, and the first one that applies decides. Only step 5 needs the format service; all the others are decided locally (`format_pair_for` returns `None` for them).

```mermaid
flowchart TD
    start(["Output port feeds input port"]) --> s1{"1 · Do the File types fit?<br/>File to File, File[] to File[]"}
    s1 -- no --> inc1["incompatible<br/>types don't fit"]
    s1 -- yes --> s2{"2 · Do both ports<br/>declare a format?"}
    s2 -- no --> unv1["unverified<br/>missing format"]
    s2 -- yes --> s3{"3 · Both formats from the<br/>same known ontology?"}
    s3 -- no --> unv2["unverified<br/>unknown or different ontology"]
    s3 -- yes --> s4{"4 · Identical formats?"}
    s4 -- yes --> ok1["compatible"]
    s4 -- no --> s5{"5 · Format service: is the output<br/>format the same as or a subclass<br/>of the input format?"}
    s5 -- yes --> ok2["compatible"]
    s5 -- no --> inc2["incompatible<br/>formats don't fit"]
    s5 -- "no answer" --> unv3["unverified<br/>not checked"]

    classDef ok fill:#e3f3ea,stroke:#1f7a4d,color:#123d27
    classDef warn fill:#fbefd9,stroke:#9a5b00,color:#4a2c00
    classDef bad fill:#f9e1df,stroke:#b3261e,color:#5a1410
    class ok1,ok2 ok
    class unv1,unv2,unv3 warn
    class inc1,inc2 bad
```

A port without a format means **unknown**, not "accepts anything". A MoveApps input that expects an `.rds` file has no ontology format, so a GeoJSON output only *might* fit it.

This also holds when only the output lacks a format, although cwltool rejects a file without a format at an input that declares one (`cwl_utils.file_formats.check_format`, "File has no 'format' defined"). Whether the file carries a format is only known at run time: a nested workflow can lose a format in its description while the file keeps it, and a tool can give its output a format by expression. The CWL specification leaves a file without a format to the runner, and other runners may check the content instead. So the connection stays *unverified*, and its message names the cwltool behaviour (fault injection case P4b, 2026-12-11; a rule rating it *incompatible* was tried on 2026-12-11 and taken back on 2026-12-12).

Ontology URLs are normalized when a component is saved (`infrastructure/format_service/ontology.py`). The SOS EO formats ontology ([github.com/dfg-sos/ontologies](https://github.com/dfg-sos/ontologies)) can be named by its schema URL `https://dfg-sos.github.io/ontologies/eo-formats.owl`, its IRI, or a pinned release such as `…/releases/eo-formats/1.0.0/eo-formats.owl`. All of them are stored as the schema URL, so two components that name it differently can still be compared: a release declares the same format IRIs as the current version. Any other `$schemas` URL is stored as declared. The format service fetches the ontology from that URL itself.

## Ranking the palette

`GET /components?rankAgainst=<id>&rankAgainst=<id>…` reuses the same pieces. Every canvas node becomes an **output frame**, in the order the builder sends them: the **selected node first**, then the others newest first. Every candidate component is scored against the frames, and the first frame it fits decides its score - so selecting a node is how the user says where to build on. Without a selection, the most recently added node stands in for that. All candidates are ranked **before** paging, so a good match on a later page still comes first.

```mermaid
flowchart LR
    canvas["Canvas nodes<br/>selected first, then newest first"] --> frames["_frames_for<br/>one frame per component<br/>with File outputs"]
    list["All filtered components<br/>search · domain · favourites"] --> cand["Candidate ports"]
    frames --> q["_ranking_questions_for<br/>distinct format questions"]
    cand --> q
    q --> ans["answer_formats<br/>cache or format service"]
    ans --> match["match_component per candidate<br/>first frame that fits wins"]
    frames --> match
    cand --> match
    match --> sort["rank_key<br/>score, then favourite, then name"]
    sort --> page["slice offset to offset + limit<br/>one page"]
```

**Score:** with *n* frames, a match in frame *i* (0 = newest) scores `2 · (n − i)`, minus 1 if the match is only unverified. A component without data inputs scores `−1` and sorts last. Ties are broken by favourites, then by name.

Ranking loads the whole filtered set per request. That's fine at this repository's size, and the format questions stay few: they're bounded by the number of distinct formats, and cached.

## Where it lives

| Path (under `app/`) | Role |
|---|---|
| `domain/compatibility/port.py` | `Port`, `FormatPair`, `FormatLookup`: the vocabulary of the rules. |
| `domain/compatibility/port_check.py` | `check_ports`, `format_pair_for`: the decision order above. |
| `domain/compatibility/ranking.py` | `match_component`, `rank_key`: palette scoring and order. |
| `domain/compatibility/format_label.py` | Which ports accept a hand-written label, and where a label came from. |
| `application/service/compatibility_service.py` | Loads the ports, collects the questions, answers them (`answer_formats`, `_check`, `_cache`), then applies the rules. |
| `infrastructure/format_service/` | HTTP client for the SOS File Format Service (it never raises; failures mean "no answer"), plus ontology URL normalization. |
| `api/routers/compatibility_router.py` | `POST /compatibility`: checks connections. |
| `api/routers/components_router.py` | `GET /components?rankAgainst=…`: the ranked palette. |

The rules are covered by `tests/domain/` (run with `make test`). The tests use a fake format service, so no running service or database is needed.
