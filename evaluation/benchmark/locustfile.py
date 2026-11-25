"""Load model of the stress test (NFR5): a user who builds a workflow in the builder.

Closed model: a fixed number of users, each sends its next request only after the answer
and a think time of 1-5 s (uniform, mean 3 s). After each think time the user picks one of
five operations, weighted 40/30/20/5/5:

  search         GET  /components   palette search as the builder sends it: 20 items with
                                    ports, ranked against the components on the canvas
  details        GET  /components/{id}
  compatibility  POST /compatibility  one connection, as the builder checks each edge
  download       GET  /components/{id}/download  a published component with its whole tree,
                                    without a token, as FR7 offers it without an account
  export         GET  /workflow-drafts/{id}/export  the user's own copy of the case study

Every simulated user is its own test account (evaluation/benchmark/output/users.json, written by
`seed_users.py tokens` against the same instance). With --processes, worker i takes the
accounts i, i + n, i + 2n, ... so no two users share an account.

Every request is also written to $LOADTEST_RAW_PREFIX_raw_<worker>.csv (start time, operation,
milliseconds, ok), because Locust's own percentiles cover the whole run including the
warm-up and its history only holds 10 s windows, which cannot be merged into one p95.

  locust -f evaluation/benchmark/locustfile.py --host http://registry-server.cloud.descartes.tools:8000 \
         --headless --processes 4 -u 100 -r 10 -t 7m --csv out/u100-run1
"""

import itertools
import json
import os
import random
from pathlib import Path

from gevent.lock import Semaphore
from locust import HttpUser, between, events, task

USERS_FILE = Path(os.environ.get("LOADTEST_USERS", Path(__file__).parent / "output/users.json"))
CASE_STUDY = json.loads((Path(__file__).parent / "fixtures/cross-domain-workflow.canvas.json").read_text())
CANVAS_COMPONENTS = [node["data"]["componentId"] for node in CASE_STUDY["nodes"]]
PAGE_SIZE = 20  # WorkflowSidebar.tsx

ACCOUNTS = json.loads(USERS_FILE.read_text())
_next_account = None
_catalog = None
_catalog_lock = Semaphore()
_raw = None


@events.request.add_listener
def record_request(request_type, name, response_time, exception, start_time=None, **_):
    """One line per request, opened on the first one, so the master process writes none."""
    global _raw
    if _raw is None:
        environment = record_request.environment
        # the workers of --processes don't get --csv, so run_series.sh passes the prefix
        prefix = os.environ.get("LOADTEST_RAW_PREFIX") or getattr(environment.parsed_options, "csv_prefix", None) or "locust"
        worker = getattr(environment.runner, "worker_index", "local")
        _raw = open(f"{prefix}_raw_{worker}.csv", "w", buffering=1 << 16)
        _raw.write("start,name,ms,ok\n")
    _raw.write(f"{start_time:.3f},{name},{response_time:.1f},{0 if exception else 1}\n")


@events.init.add_listener
def remember_environment(environment, **_):
    record_request.environment = environment


@events.quitting.add_listener
def close_raw(**_):
    if _raw is not None:
        _raw.close()


def next_account(environment) -> dict:
    """The next unused account of this worker process."""
    global _next_account
    if _next_account is None:
        index = getattr(environment.runner, "worker_index", 0)
        step = getattr(environment.parsed_options, "processes", 1) or 1
        step = step if step > 0 else os.cpu_count()
        _next_account = itertools.count(index, step)
    i = next(_next_account)
    if i >= len(ACCOUNTS):
        raise RuntimeError(f"more users than the {len(ACCOUNTS)} accounts in {USERS_FILE}")
    return ACCOUNTS[i]


def catalog(client, headers) -> dict:
    """Ids, search terms and port pairs of the published components, loaded once per process
    and outside the measurement (name '_setup')."""
    global _catalog
    with _catalog_lock:
        if _catalog is None:
            items, offset = [], 0
            while True:
                response = client.get(
                    "/components",
                    params={"includeParameters": "true", "limit": 50, "offset": offset},
                    headers=headers,
                    name="_setup",
                )
                page = response.json()
                items += page["content"]
                offset += 50
                if offset >= page["totalElements"]:
                    break
            ports = [(c["id"], p) for c in items for p in c.get("parameters") or []]
            outputs = [(cid, p["name"]) for cid, p in ports if p["direction"] == "output" and "File" in str(p["cwlType"])]
            inputs = [(cid, p["name"]) for cid, p in ports if p["direction"] == "input" and "File" in str(p["cwlType"])]
            words = sorted({w.lower() for c in items for w in c["name"].replace("_", " ").replace("-", " ").split() if len(w) > 3})
            _catalog = {"ids": [c["id"] for c in items], "outputs": outputs, "inputs": inputs, "words": words}
        return _catalog


class BuilderUser(HttpUser):
    wait_time = between(1, 5)

    def on_start(self):
        account = next_account(self.environment)
        self.draft_id = account["draftId"]
        self.headers = {"Authorization": f"Bearer {account['token']}"}
        self.catalog = catalog(self.client, self.headers)

    @task(40)
    def search(self):
        # half the time the palette is just open, half the time the user types a term
        term = random.choice(self.catalog["words"]) if random.random() < 0.5 else None
        params = {
            "limit": PAGE_SIZE,
            "includeParameters": "true",
            "rankAgainst": CANVAS_COMPONENTS,
            "favoritesFirst": "true",
            "includeMyDrafts": "true",
        }
        if term:
            params["search"] = term
        self.client.get("/components", params=params, headers=self.headers, name="search")

    @task(30)
    def details(self):
        component_id = random.choice(self.catalog["ids"])
        self.client.get(f"/components/{component_id}", headers=self.headers, name="details")

    @task(20)
    def compatibility(self):
        (source, source_port), (target, target_port) = random.choice(self.catalog["outputs"]), random.choice(self.catalog["inputs"])
        connection = {"sourceComponentId": source, "sourcePort": source_port, "targetComponentId": target, "targetPort": target_port}
        self.client.post("/compatibility", json={"connections": [connection]}, headers=self.headers, name="compatibility")

    @task(5)
    def download(self):
        component_id = random.choice(self.catalog["ids"])
        self.client.get(f"/components/{component_id}/download", name="download")

    @task(5)
    def export(self):
        self.client.get(f"/workflow-drafts/{self.draft_id}/export", headers=self.headers, name="export")
