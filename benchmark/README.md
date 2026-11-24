# Stresstest

Dieser Ordner enthält alles, um den Stresstest der Masterarbeit zu wiederholen: Datenbestand anlegen, Last erzeugen, messen und auswerten. Die Ergebnisse der Messung vom November 2026 liegen in `results/` (siehe `results/README.md`). Die Entscheidungen zum Aufbau stehen mit Begründung im Changelog der Thesis (`changelog/04_approach.md` A49/A50 zu NFR5, `changelog/06_evaluation.md` E1/E2).

Der Stresstest besteht aus zwei Experimenten:

- **E1, Lastreihe:** Wie skaliert das Repository unter steigender Last, und hält es NFR5 ein? Locust simuliert N gleichzeitige Nutzer des Builders, für N von 1 bis 1000.
- **E2, Kompatibilitätsprüfung:** Bleibt die Prüfung schnell, und blockiert ein Ausfall des Format Service nicht? Einzelne Prüfungen in fünf Zuständen (A–E), ohne Hintergrundlast.

## Aufbau

```
 load-generator                               registry-server (System under Test)
 ┌──────────────────────────────┐   HTTP     ┌───────────────────────────────────────┐
 │ Locust / compat_probe.py     ├──────────▶ │ nginx ─▶ Backend (8 Worker)           │
 │ run_series.sh                │            │            │           │              │
 │ run_special_case.sh          │   ssh      │        Postgres   Format Service      │
 │                              ├──────────▶ │ restore_dataset.sh, stats_*.sh        │
 └──────────────────────────────┘            └───────────────────────────────────────┘
```

Last und Steuerung laufen auf `load-generator`. Er steuert `registry-server` per ssh (Restore, Neustarts, `docker stats`), damit ein Abbruch der eigenen Verbindung keinen Lauf beendet. Lange Läufe startet man in `tmux`.

## Die Skripte

| Skript | läuft auf | Zweck |
| --- | --- | --- |
| `seed_movestore.py` | lokal | packt die MoveStore-Apps über die API des Repositorys und veröffentlicht sie (Datenbestand) |
| `seed_users.py seed` | lokal | legt die Testnutzer `loadtest-0001` … `loadtest-1000` an und gibt jedem eine Kopie des Fallstudien-Drafts |
| `seed_users.py tokens` | `load-generator` | loggt alle Testnutzer ein und schreibt `output/users.json` (Token und Draft-ID je Konto), nur 24h gültig! |
| `fixtures/cross-domain-workflow.canvas.json` | – | Canvas der Fallstudie, Vorlage für die Drafts der Testnutzer |
| `restore_dataset.sh` | `registry-server` | spielt den Dump ein, startet das Backend neu, prüft, dass nginx das Backend erreicht |
| `wait_healthy.sh` | `registry-server` | wartet bis zu 90 s auf `/health` des Backends |
| `stats_start.sh`, `stats_stop.sh` | `registry-server` | schreibt `docker stats` etwa alle 5 s mit Zeitstempel mit |
| `locustfile.py` | `load-generator` | Lastmodell: geschlossen, Denkzeit 1–5 s, Suche 40 / Detail 30 / Kompatibilität 20 / Download 5 / Export 5, eine Rohzeile je Anfrage |
| `run_series.sh` | `load-generator` | **E1**: je Stufe und Lauf Restore, Mitschnitt und Locust (2 min Aufwärmen + 5 min Messen) |
| `compat_probe.py` | `load-generator` | einzelne Kompatibilitätsprüfungen der Fallstudien-Kante mit Formaten, eine JSON-Zeile je Prüfung |
| `run_special_case.sh` | `load-generator` | **E2**: stellt die Fälle A–E auf `registry-server` her und misst jeweils mit `compat_probe.py` |
| `analyze_series.py` | lokal | wertet E1 aus den Rohdaten aus: `summary.csv` (Perzentile, Durchsatz, mittlere Antwortzeit, Fehlerrate, NFR5) und `resources.csv` (CPU) |
| `analyze_special.py` | lokal | wertet E2 aus: `compat-cases.csv` |

Die Python-Skripte brauchen außer `locustfile.py` nur die Standardbibliothek. Ergebnisse landen in `output/` (in `.gitignore`), archivierte Ergebnisse in `results/`.

## Ablauf

### 1. VMs vorbereiten

Zwei Linux-VMs im selben Netz, zum Beispiel `registry-server` (8 vCPU) und `load-generator` (4 vCPU).

- **Beide:** das Code-Repo nach `~/2026-ma-julius-arzberger` klonen (Deploy Key nur mit Lesezugriff) und auf einen festen Commit setzen. Den Hash notieren.
- **`registry-server`:** Docker und Docker Compose.
- **`load-generator`:** Python mit `venv` (unter Ubuntu `sudo apt install python3-venv`) und Locust in einer eigenen Umgebung:
  ```bash
  python3 -m venv ~/locust-venv && ~/locust-venv/bin/pip install locust==2.47.0
  ```
- **ssh von `load-generator` zu `registry-server`** unter dem Alias `registry-server`, mit einem eigenen Schlüssel ohne Passphrase:
  ```bash
  ssh-keygen -t ed25519 -N "" -f ~/.ssh/id_ed25519_sut
  # Host registry-server in ~/.ssh/config eintragen, den .pub-Schlüssel auf registry-server
  # in ~/.ssh/authorized_keys anhängen, dann prüfen:
  ssh registry-server hostname
  ```

### 2. System auf `registry-server` starten

```bash
cd ~/2026-ma-julius-arzberger
cp backend-python/.env.example backend-python/.env   # JWT_SECRET setzen: openssl rand -hex 64
docker compose up -d --build
curl localhost:8000/health        # {"status":"ok","database":"connected"}
curl localhost:8080/api/health    # dasselbe über nginx
```

Die `.env` muss die aktuellen Werte aus `.env.example` haben, insbesondere `FORMAT_SERVICE_TIMEOUT=2` und `FORMAT_SERVICE_OUTAGE_COOLDOWN=30`. Ein Wert in der `.env` überschreibt den Standard im Code.

### 3. Datenbestand

**Schnell, mit dem archivierten Dump:**

```bash
unzip results/stresstest-2026-11-20.zip -d output/
scp output/stresstest-2026-11-20/dataset-2026-11-19.dump registry-server:~/
ssh registry-server '~/2026-ma-julius-arzberger/benchmark/restore_dataset.sh'
```

**Vollständig neu aufbauen** (lokal, gegen eine frische Instanz, danach als Dump übertragen):

1. Leere Datenbank: `docker compose down`, Volume `<projekt>_postgres_data` entfernen, `docker compose up -d`.
2. MoveStore-Apps packen und veröffentlichen. Braucht einen `GITHUB_TOKEN` in der `.env` im Wurzelverzeichnis (Lesezugriff auf öffentliche Repos genügt):
   ```bash
   python3 benchmark/seed_movestore.py     # Protokoll in output/seed_movestore.csv
   ```
   Eingabe sind die Apps aus `automated-packaging/evaluation/output/results.csv`, die sich in der RQ1-Auswertung packen ließen.
3. Von Hand über die Oberfläche: die EO-Komponenten der Fallstudie und den Africapolis-Workflow hochladen, den Workflow `cross-domain-workflow` im Builder bauen und **alles veröffentlichen**. Ein Draft eines anderen Nutzers gilt beim Export als fehlend, die Testnutzer brauchen veröffentlichte Komponenten.
4. Den Canvas der Fallstudie als Vorlage sichern, falls er sich geändert hat:
   ```bash
   docker compose exec -T postgres psql -U moveapps -d component_repository -tAc \
     "select canvas_state from workflow_drafts where name='cross-domain-workflow'" \
     > benchmark/fixtures/cross-domain-workflow.canvas.json
   ```
5. Testnutzer anlegen (etwa 2 min, die ersten drei Exporte werden dabei geprüft):
   ```bash
   python3 benchmark/seed_users.py seed --count 1000
   ```
6. Dump ziehen und auf `registry-server` übertragen:
   ```bash
   docker compose exec -T postgres pg_dump -U moveapps -d component_repository -Fc > dataset.dump
   scp dataset.dump registry-server:~/ && ssh registry-server '~/2026-ma-julius-arzberger/benchmark/restore_dataset.sh ~/dataset.dump'
   ```

### 4. Tokens auf `load-generator` erzeugen

Ein Token ist mit dem `JWT_SECRET` der Instanz signiert, die ihn ausstellt, und gilt 24 h. Deshalb direkt vor der Messung und direkt gegen `registry-server` erzeugen (etwa 9 min für 1000 Konten):

```bash
cd ~/2026-ma-julius-arzberger
python3 benchmark/seed_users.py tokens \
  --api http://registry-server.cloud.descartes.tools:8000 \
  --mailhog http://registry-server.cloud.descartes.tools:8025
```

Ein Restore zwischen den Läufen macht die Tokens nicht ungültig, weil die Nutzer-IDs im Dump gleich bleiben.

### 5. E2: Kompatibilitätsprüfung

Vor E1, damit ein Befund, der eine Änderung am Code nach sich zieht, nicht eine fertige Lastreihe entwertet. Etwa 20 min.

```bash
tmux new -s special 'benchmark/run_special_case.sh 2>&1 | tee ~/special.log'
```

Ergebnis in `output/special-<Zeit>/`: je Fall eine JSON-Datei (`A.jsonl` … `E.jsonl`) und `commit.txt`. Fall E ersetzt den Format Service durch einen Container, der Verbindungen annimmt und nie antwortet. `docker compose pause` taugt dafür nicht, weil ein angehaltener Container Verbindungen sofort ablehnt.

### 6. Durchstich

Ein kurzer Lauf prüft den ganzen Ablauf, bevor die Reihe Stunden belegt:

```bash
OUT=benchmark/output/smoke benchmark/run_series.sh 10 1
```

Danach prüfen: keine Fehler in `u10-r1_failures.csv`, Rohdateien `u10-r1_raw_*.csv` vorhanden, Lastgenerator in `u10-r1-vmstat.log` weitgehend untätig.

### 7. E1: Lastreihe

```bash
tmux new -s series 'OUT=benchmark/output/series-$(date +%Y%m%d) \
  benchmark/run_series.sh "1 50 100 200 300 400 500 750 1000" 5 2>&1 | tee ~/series.log'
```

- **Die Last geht über nginx** (Standard `API=http://registry-server.cloud.descartes.tools:8080/api`), so wie echte Clients die API erreichen. Nicht direkt an uvicorn (Port 8000) messen: uvicorn schließt ungenutzte Verbindungen nach 5 s, und mit 1–5 s Denkzeit entstehen Verbindungsabbrüche, die es im Betrieb hinter nginx nicht gibt.
- 9 Stufen × 5 Läufe × etwa 8 min ≈ 6 h. Die ganze Reihe an einem Stück messen: Die Leistung einer geteilten VM schwankt zwischen Tagen, Läufe verschiedener Tage sind nicht vergleichbar.
- Mitlesen: `ssh load-generator`, dann `tmux attach -r -t series` (lösen mit `Ctrl-b d`, ohne `-r` bricht `Ctrl-c` die Reihe ab). Fortschritt: `grep -c '^==' ~/series.log`.

Variablen von `run_series.sh` mit Standardwert: `API` (nginx, siehe oben), `OUT` (`output/series-<Zeit>`), `DURATION` (7m), `SPAWN_RATE` (10), `PROCESSES` (4), `SUT` (`registry-server`). `run_special_case.sh` geht dagegen direkt an uvicorn (Port 8000), weil es einzelne Prüfungen ohne wiederverwendete Verbindungen schickt.

### 8. Auswerten

Ergebnisse von `load-generator` holen und lokal auswerten:

```bash
scp -r load-generator:2026-ma-julius-arzberger/benchmark/output/series-<datum> benchmark/output/
python3 benchmark/analyze_series.py benchmark/output/series-<datum>          # summary.csv, resources.csv

python3 benchmark/analyze_special.py --out benchmark/output/compat-cases.csv \
  "8 workers=benchmark/output/special-<zeit>"                                # compat-cases.csv
```

`analyze_series.py` verwirft je Lauf die ersten 120 s (`--warmup`), berechnet je Operation p50/p95/p99 aus den Rohdaten, mittelt über die Läufe einer Stufe mit 95-%-Konfidenzintervall und prüft NFR5 (p95 ≤ 1 s für Suche, Detail und Kompatibilität, ≤ 10 s für Download und Export, Fehlerrate < 1 %).

### 9. Aufräumen

- Deploy Keys in GitLab entfernen.
- Auf `registry-server` die Zeile des Schlüssels von `load-generator` aus `~/.ssh/authorized_keys` löschen.
- `output/users.json` auf `load-generator` löschen.
