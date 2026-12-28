# physiology-core

Local-first personal physiology: connect anatomical identity, geometry, movement definitions, authored observations and historical executions. The local React/Three.js and FastAPI/SQLite application now includes a movement library, reviewed anatomical knowledge, and a complete ordered workout lifecycle.

## Launch the application on Arch Linux
From your existing checkout:
```sh
git pull
sudo pacman -S --needed python nodejs npm
./launch.sh
```
Open http://127.0.0.1:8765 in Firefox or Chromium. Ctrl+C stops the local server.
First run creates a Python virtual environment and installs pinned npm packages from the lockfile. The launcher builds the frontend and serves it with the API on loopback only. If the generated anatomy does not already exist, run the asset workflow below first.

The SQLite database is in `$XDG_DATA_HOME/physiology-core/physiology.sqlite3` (defaults to `~/.local/share/physiology-core/physiology.sqlite3`); override via `PHYSIOLOGY_DB` if desired. Back it up separately when the app is stopped. It is not part of Git. Do not expose this unauthenticated local application over the network.

### First workflow
1. Rotate (left drag), pan (right drag), zoom (scroll), click a muscle or bone to select it. The left registry also selects structures. Use Isolate, Toggle visibility, Show all and Frame.
2. On Anatomy, enter a note and save. Notes are independent timestamped records.
3. Create a movement from the selected anatomy, or from Movements. Check as many structures as needed, then save.
4. Select Record on a movement, enter resistance (lb/kg), repetitions and time, and record the execution.
5. Return to each associated anatomical structure or History. The same execution ID is retrieved from all associated structures. Reload/restart and it remains available.
6. Editing a movement preserves the historical execution's name and anatomical associations as captured at recording; future executions use the updated definition.

No loading magnitude is attributed to any individual muscle. An association records possible involvement, not a measurement of muscle force. The current scope is resistance/repetition sets, planning and recording; no clinical assessments or calculated muscle loading.

## Pass 2 — movement library and workouts

1. In Movements, use **Add starter movement names** if desired. This opt-in, idempotent action registers 16 common names only; it does not invent evidence or prescribe a routine. Search by name or description. A movement may have zero anatomical associations; register and record it immediately.
2. Use **Knowledge** on a movement to inspect its stable ID, effective links, proposals, authors, evidence, and revision history. Propose an association/revision with a role, phase, explanation and one or more real source citations. Accept or reject each proposal. Review status means the local reviewer accepted it, not that the software independently verified the science. Click an association’s anatomical name to inspect the exact ID in the model and registry while keeping your review open. Selecting from the registry or model also leaves the active workspace and proposal controls in place. The inspected structure displays its full name, stable ID, laterality, and geometry availability. Related model parts are listed only when explicitly grouped in the imported registry; each is a separate inspection, not a substitute for the proposed identity. A geometry-free record does not highlight any mesh. Use the Anatomy tab explicitly to open the detailed anatomical record. Simple movement-editor checkboxes remain available for unverified manual links.
3. Register missing anatomy in the left registry without importing geometry. Select it by its stable ID or name to view notes and history. Use a confirmed FMA ID when available, otherwise a locally assigned UUID. Geometry-free records have no highlight/visibility controls.
4. In **Workouts**, create a dated plan, choose library movements and add individual sets, enter planned resistance and exact/ranged repetitions, group supersets, copy sets, and reorder with arrows. Save before starting. Each planned set keeps its identity across reorder; after starting the original plan is immutable.
5. Begin the workout, record actual values against a planned set, skip sets as needed, or add an unplanned set. The actual chronology is timestamp-ordered, with recording order as tie-breaker. Finish after every planned set is recorded or skipped. Unscheduled executions can still be recorded from Movements.
6. Inspect the plan and its actual chronology from Workouts; inspect movement executions and workouts from Knowledge; select anatomy to see related plans and executions. An execution reached through a later effective association is explicitly labeled **Linked by current knowledge**. Its captured association IDs are never rewritten. A removed association does not remove historical recorded links.

### Migration and personal data

Pass 2 introduced schema version 2; Pass 3 upgrades versions 1 and 2 to version 3 in a SQLite transaction. The app makes a separate SQLite backup named `physiology.sqlite3.pre-pass2-*.bak` (from version 1) or `physiology.sqlite3.pre-pass3-*.bak` (from version 2) next to the original database before upgrading. It retains original movement, note, execution and anatomy IDs. Existing movement links are migrated as unverified, with migration provenance. A failed migration rolls back; keep the backup. To return to Pass 1, stop the app and use the verified version-1 backup rather than opening a newer DB with the old code. New records made after migration won't be in the old backup. Never commit DB or backup files.

### Agent interface

With the app running, existing agents can use a documented local HTTP API or the standard-library CLI. They must not access the database directly. The CLI prints JSON and exits nonzero on errors.

```sh
python agent.py movements
python agent.py anatomy
python agent.py register-movement "A new movement"
python agent.py inspect MOVEMENT_ID
python agent.py register-anatomy "Structure name" --kind muscle --laterality right
python agent.py propose MOVEMENT_ID ANATOMY_ID --author "Research agent" \
  --role "Research-supported role" --phase "Applicable phase" \
  --explanation "Explain evidence and limitations" --source "Real bibliographic citation or DOI URL"
python agent.py review PROPOSAL_ID accept --reviewer "Your name"
```

Placeholders above are not scientific evidence. Research agents should resolve exact anatomical IDs and supply actual, checked sources. Agent proposals are pending until explicitly accepted by a reviewer. Rejecting does not change effective links. Stale proposals cannot be accepted over a newer active revision; re-propose after inspection. The local app is intentionally unauthenticated, so author/reviewer labels are declared provenance, not authenticated identities. The CLI review command is for explicit reviewer-authorized decisions, not automatic agent approval.

| API | Purpose |
|---|---|
| GET /api/movements, GET /api/anatomy | Inspect library and anatomy registry |
| POST /api/movements | Register name and optional description/links |
| POST /api/anatomy | Register a geometry-free anatomical identity |
| GET /api/movements/{id} | Details, evidence, executions, workouts |
| GET /api/movements/{id}/associations | Effective revision and complete history |
| POST /api/movements/{id}/associations | Pending proposal: anatomy_id, action, role, phase, explanation, sources, author, author_kind |
| POST /api/associations/proposals/{revision_id}/review | Explicit acceptance/rejection: decision, reviewer, note |
| GET/POST /api/workouts; GET/PUT /api/workouts/{id} | Plan, read, edit ordered individual sets |
| POST /api/workouts/{id}/state | Start or finish |
| POST /api/workouts/{id}/sets/{set_id}/skip | Skip with optional note |
| POST /api/executions | Record actual set, optionally workout_id and planned_set_id |

Open http://127.0.0.1:8765/docs for full request schemas, or use the app. No network exposure, embedded AI model, synchronization, or anatomical loading estimates are introduced.

### Tests
```sh
# After running the asset workflow:
.venv/bin/python -m pip install -r backend/requirements-dev.txt
.venv/bin/python -m unittest discover -s tests -v
(cd frontend && npm run build)
```
The API tests use temporary databases, not personal records. Optional real-browser smoke test: install Python playwright and its Chromium browser, start the app with a fresh temporary PHYSIOLOGY_DB, and run `PHYSIOLOGY_TEST_URL=http://127.0.0.1:8765 python tests/browser_smoke.py`. Do not run the smoke test against your real data, as it creates test records.

## Pass 3 — training cycles, prescriptions, sources and demonstrations

- **Workouts** remains the dated session workspace. Existing workout IDs, planned set IDs, movement IDs, actual executions, skip states, anatomical snapshots and association revisions are unchanged. Creating or editing a planned session resolves its ordered prescription automatically. Started sessions cannot be edited. **Fork / repeat** opens an editable copy, with a new session date, but creates no record until saved.
- **Programs** shows independent immutable prescriptions and ordered training/rest cycles. A prescription is uniquely identified by its ordered sequence of movement IDs, authored resistance (including unspecified), unit, repetition bounds and ordered superset membership (not title, date, set IDs, technique information or actual performance). Numerically equal values such as 20 and 20.0 match; lb and kg remain distinct authored units. The first registered name is retained when content is reused. A changed sequence creates a new prescription or reuses an existing identical one. A changed fork records a derivation event, including a return to earlier content; unchanged drafts do not create a duplicate or a self-edge. The graph is a history of derivation events, not necessarily a tree.
- Select a prescription to see its sets, derivations, and chronological sessions. Use **Fork draft** to prepare changes without scheduling a session, or **Schedule session** to repeat it. Program days refer to prescriptions (or rest); edit the cycle to adopt a newly forked prescription. Scheduling explicitly selects a date/time and program day; cycles repeat by choosing the next slot, not by an automatic calendar scheduler. Changing a cycle does not reschedule existing sessions. A scheduled session retains its original prescription, slot ID, day label and position. Editing a planned session may change its prescription without changing the program.
- **Resources** registers a website, video, article, book or other source once and links it to multiple movements. Exact URLs (or exact title/citation for non-URL sources) reuse the first record. Resource notes document discovery; they do not automatically count as anatomical evidence.
- **Movements → Knowledge** has research resources, demonstrations and technique notes. Select a resource, link it, and add a demonstration. Use kind **link** for YouTube or other webpage references; start/end are seconds. The link opens YouTube at the start timestamp (the end is retained as metadata, not enforced on external sites). Direct video URLs and local videos use browser media controls and temporal fragments; GIF/image references display on demand. Use **Make preferred** to choose a demonstration for the recording form. Only upload media you own or are authorized to store; the application does not fetch or download videos. Local files are limited to 50 MiB, MP4/WebM/GIF/PNG/JPEG/WebP, with basic format validation. Playback depends on browser codecs/server support. External media is loaded only when requested. No personal recordings or camera capture yet.
- Technique notes are authored, timestamped and optionally source-linked. Association proposals can cite registered resource IDs as well as textual citations; their reviewed revision retains those links independently of movement research. Evidence still needs human review.
- Personal local media is stored in a private directory next to the SQLite DB named `physiology.sqlite3.media/` (using the configured database filename). Back up that directory together with the database; neither belongs in Git. A version-2 database backup is made automatically before upgrading and the migration retains every existing session. Stop the application and restore the verified pre-Pass-3 backup if rolling back; newer data will not be in that backup.

### Contextual investigations

Choose **Prepare agent investigation** in a research resource, movement, prescription, program or anatomical structure. Copy the generated context to an agent that can reach the running local API. Context includes stable IDs, existing associations/revisions, sources, technique and demonstrations, and registry identities; it intentionally does not include your execution history. A workout scope uses the **prescription ID** rather than session ID. The anatomy scope includes associated/proposed movements, including retired links; an agent can investigate candidates using the registry and movement library. The resource scope may contain no movements yet. This prepares structured delegations; it does not launch an autonomous external agent or transmit personal information automatically.

```sh
python agent.py resources
python agent.py prescriptions
python agent.py programs
python agent.py context resource RESOURCE_ID
python agent.py context movement MOVEMENT_ID
python agent.py context workout PRESCRIPTION_ID
python agent.py context program PROGRAM_ID
python agent.py context anatomy ANATOMY_ID
python agent.py register-resource "Source title" --kind video --source-url "https://example.org/video"
python agent.py link-resource MOVEMENT_ID RESOURCE_ID --note "Reason for inclusion"
python agent.py demonstration MOVEMENT_ID RESOURCE_ID "Technique segment" --kind link --source-url "https://example.org/video" --start 20 --end 35
python agent.py technique MOVEMENT_ID "Checked technique cue" --resource-id RESOURCE_ID --author "Research agent"
python agent.py propose MOVEMENT_ID ANATOMY_ID --author "Research agent" --role "Checked role" --resource-id RESOURCE_ID --explanation "Evidence and limitations"
```

The examples use placeholders, not evidence. Cite actual checked material and leave anatomical proposals pending. Agents may author research notes/demonstration references directly; only explicitly authorized human review should accept/reject anatomical proposals.

| API | Purpose |
|---|---|
| GET/POST /api/prescriptions | List and resolve content; POST name, sets, optional source_id |
| GET /api/prescriptions/{id} | Prescription, sets, derivations, sessions |
| POST /api/prescriptions/{id}/schedule | scheduled_at, optional program_day_id |
| GET/POST /api/programs; GET/PUT /api/programs/{id} | Ordered days (label, prescription_id nullable for rest, existing day id on edits), revision guard |
| GET/POST /api/resources; GET /api/resources/{id} | Register/read title, kind, URL or citation, notes |
| GET /api/movements/{id}/research | Linked sources, demos and technique |
| POST /api/movements/{id}/resources | resource_id, optional note |
| POST /api/movements/{id}/demonstrations | resource_id, title, kind, URL or media_base64 + media_type + media_name, optional start_seconds/end_seconds |
| PUT /api/movements/{id}/preferred-demonstration | demonstration_id or null |
| POST /api/movements/{id}/technique | body, author, optional resource_id |
| GET /api/media/{demonstration_id} | Read private local reference media |
| GET /api/delegations/{scope}/{id} | Context for resource, movement, workout (prescription), program, anatomy |
| POST /api/movements/{id}/associations | Existing proposal fields plus optional resource_ids |

API schema remains available at /docs. No cloud service, mobile connectivity, camera, physiological metrics, or nutrition is included.

## Prescription fidelity (schema 4)

In both **Programs → Prescriptions** and **Workouts → Edit plan**, leave resistance blank
for an undetermined working weight, or enter `0` for an explicit zero. Enter the
minimum reps and optionally the maximum; a blank maximum (or one equal to the minimum)
means an exact count. For example, 8 and 10 means 8–10, not 8 or 9. Give adjacent sets the
same superset label (at least two); use a different label for each round. Each set
retains its own planned position and session ID, and each is recorded or skipped
independently. Reorder whole rounds or their members by moving individual rows;
non-contiguous or single-member groups are rejected. Actual execution order is
recorded by performed time, independently of prescribed order.

An unchanged fork reuses its immutable prescription, including when equivalent
superset labels are renamed. Changing range bounds, unknown versus zero weight,
units, membership or set order creates/reuses a different prescription. Scheduling,
program cycles and workout edits retain the authored fields. When recording actuals,
a range leaves the actual rep count blank until entered; an unspecified resistance
leaves the weight blank. Actual reps must be one positive integer. An actual blank
weight records unknown, never zero. The deviation indicator tests reps against the
inclusive planned range and compares known weights/units only when both are known.
A missing actual weight against a known plan is separately labeled.

### Agent API and CLI

The existing JSON endpoints accept the following set fields (movement IDs must
already exist). `repetitions` remains the exact count or range minimum for backwards
compatibility; `repetitions_max` is null/omitted for exact counts.
`resistance` is a required number or explicit JSON null. `superset_group` is a
string label or null/omitted; persisted labels are normalized in execution order.
Use different labels for separate rounds.

```json
{
  "name": "Example push",
  "sets": [
    {"movement_id":"EXISTING_ID_A","resistance":null,"unit":"lb","repetitions":8,"repetitions_max":10,"superset_group":"A"},
    {"movement_id":"EXISTING_ID_B","resistance":0,"unit":"lb","repetitions":12,"superset_group":"A"}
  ]
}
```

Save that JSON with real movement IDs to a local file, then from the repository:

```sh
python agent.py movements
python agent.py save-prescription --file plan.json
python agent.py schedule-prescription PRESCRIPTION_ID 2026-12-28T15:00:00-06:00
python agent.py workout-state WORKOUT_ID start
python agent.py record-execution --file actual.json
python agent.py skip-set WORKOUT_ID SET_ID --note "Skipped"
python agent.py workout-state WORKOUT_ID finish
```

For a fork, include `source_id` in the prescription JSON. To create a dated workout
directly, use `save-workout --file plan.json` with the required `scheduled_at`;
to edit a planned workout pass `--id WORKOUT_ID` with its current revision and
existing set IDs. All JSON commands also accept `--file -` for stdin. An execution
payload includes `movement_id`, optional `workout_id` and `planned_set_id`,
`resistance` (number or null), `unit`, exact integer `repetitions`,
`performed_at` (timezone required), and optional `notes`. See /docs for validation.

### Migration and tests

Startup migrates existing schema 1–3 databases transactionally. For schema 3 it
creates a permission-restricted SQLite backup next to the database named
`*.pre-pass4-*.bak`; older versions retain their existing pre-pass2/pre-pass3 backup
conventions. Existing exact counts, numeric zero, execution IDs, planned-set IDs,
prescription IDs and derivations, anatomy and research records remain unchanged.
Old prescription equivalence keys are rebuilt from the existing authored values,
and foreign-key integrity is checked before committing. Stop the app before pulling
and restarting the Arch launcher. The backup remains local and gitignored.

Run tests against generated anatomy and a temporary database, never the personal DB:

```sh
python -m unittest discover -s tests -p 'test*.py'
(cd frontend && npm run build)
# Terminal 1: start an isolated server (requires installed backend dependencies).
test_dir=$(mktemp -d)
PHYSIOLOGY_DB="$test_dir/test.sqlite3" python -m uvicorn backend.app:app --host 127.0.0.1 --port 18765
# Terminal 2: run against that fresh test database, not the normal launcher.
PHYSIOLOGY_TEST_URL=http://127.0.0.1:18765 CHROMIUM=/usr/bin/chromium python tests/prescription_browser.py
```

Scientific confidence, evidence classification and anatomical part–whole knowledge
are intentionally outside this pass.

## Asset acquisition on Arch Linux

```sh
sudo pacman -S --needed blender python curl git
bash anatomy/fetch.sh
```

The initial fetch obtains official metadata and only the 11 source OBJ members needed for the experiment via HTTP range requests; it checks archive revision consistency and original ZIP CRCs. If the server stops supporting ranges, run `bash anatomy/fetch.sh --full` to download the complete 136 MiB archive. No third-party download service is used. When a generated model already exists, `fetch.sh` verifies and retains it instead of reverting to the original eleven meshes.

### Add anatomical geometry without discarding research

With the application running, acquire geometry by an already registered, exact FMA identity:

```sh
python agent.py acquire-geometry FMA13373
```

The command inspects the existing anatomy through the local API, checks the official
BodyParts3D 4.0 IS-A metadata, and accepts only a unique exact concept-to-element
mapping with a matching registered name and laterality. It currently supports
muscle and bone geometry. It downloads only missing original OBJ members using
the existing CRC-checked range pipeline, or uses the verified local archive/cache.
The original selection and coordinates, source hashes, existing manifest entries,
and individual GLBs are retained. There is no DB write or automatic anatomical
association, and the process never silently substitutes a related identity.

A successful request stages a complete, verified combined model in the ignored
`anatomy/generated.pending/` directory. Multiple successful requests can accumulate
before activation. Stop the app (Ctrl+C), then run `./launch.sh` again; the launcher
verifies and activates the staged files before the database and viewer load. The
previous verified model remains in `anatomy/generated.previous/`. Startup
updates geometry fields on the same anatomy IDs without overwriting their authored
names, kinds or laterality, notes, associations, proposal history, resources or
executions. Do not run multiple launchers simultaneously. The active model is not
modified during acquisition; if download or verification fails, the existing model
remains usable. Re-running acquisition for included anatomy is idempotent.

`FMA13373` (right pectoralis major) has no exact catalog or element record in the
official 4.0 IS-A metadata. The command returns `unavailable` (exit 3) and reports
name-match candidates, not verified ontology links. The source does have three
separate exact FMA parts: `FMA34690` clavicular, `FMA45874` abdominal, and
`FMA79979` sternocostal. Register these independently if desired; they must not be
relabelled as the whole muscle. The whole muscle remains geometry-free. To acquire the independently identified
clavicular part (skip registration if it already exists):

```sh
python agent.py register-anatomy "clavicular part of right pectoralis major" --fma FMA34690 --kind muscle --laterality right
python agent.py acquire-geometry FMA34690
# Stop the running launcher, then:
./launch.sh
```

The official OBJ header for FJ1447 confirms FMA34690 / BP5582 / FJ1447.
The acquisition verifies the header against the exact catalog entry and records the
source CRC and SHA-256 in the manifest. A source element cannot be assigned to
multiple anatomical identities. If range requests fail, `bash anatomy/fetch.sh --full`
caches the complete source archive without replacing the existing model.

`FMA34680` (clavicular part of right deltoid) maps uniquely to `FJ1468`.
The geometry verifier checks each exported ID, source element, identity transform,
and metre-scale bounds. Test the API with a temporary DB, never your personal DB.

With the app stopped and **no pending build**, a previous generation can be restored
without deleting the current one or changing anatomical identities/history:

```sh
test ! -e anatomy/generated.pending && \
  python anatomy/verify_glb.py anatomy/generated.previous && \
  mv anatomy/generated "anatomy/.geometry-rollback-$(date +%s)" && \
  mv anatomy/generated.previous anatomy/generated
./launch.sh
```

The next launch reconciles geometry availability only. If a move fails, stop and
restore the saved directory before launching. The initial selection and added records
are retained across normal restarts; the launcher only retains the immediately
previous generation automatically.

Opt-in actual Blender/CLI/Three.js test using a temporary database and asset copies:
requires the original baseline (or a retained previous baseline without FMA34690),
raw source cache, Playwright, and Chromium.

```sh
(cd frontend && npm run build)
CHROMIUM=/usr/bin/chromium python tests/geometry_integration.py
python -m unittest discover -s tests -p 'test*.py'
```

The integration verifies refusal for FMA13373, independent acquisition of FMA34690,
byte-identical existing individual GLBs, stage/restart activation, actual WebGL
raycasts (including the new mesh), hiding/isolation, unchanged proposal and
execution history, rollback and SQLite integrity.

Outputs (gitignored):
- `anatomy/generated/right_upper_limb.glb`: independently named nodes in one scene.
- `anatomy/generated/parts/FMA*.glb`: individual assets with the same global frame.
- `anatomy/generated/manifest.json`: concept, representation and element IDs, bounds, counts, source SHA-256, attribution, license, conversion and local muscle groups.

Open the combined GLB in Blender (File > Import > glTF 2.0) and frame all objects with Home. Select a named node in the Outliner. The frontend consumes the file in Three.js, using GLTFLoader and Raycaster; node extras.anatomy_id is the lookup key. Application data remains in a separate local SQLite database outside Git. Do not store personal measurements in this repo.

## Research and validation (2026-12-28)

**Recommended source:** BodyParts3D release 4.0 IS-A tree, 99%-reduced polygon archive (2,234 meshes). Metadata consists of TSV concept/name/representation records, concept-to-element mapping (can be many-to-many), and separate IS-A/PART-OF relationship tables. Use concept ID for anatomical identity and element ID for source geometry. Some compound concepts lack a dedicated mesh. Model-specific geometry is not automatically the anatomy ontology.

- [Official download](https://dbarchive.biosciencedbc.jp/en/bodyparts3d/download.html)
- [Release documentation](https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/README_e.html)
- [License](https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html)
- [License update notice](https://dbarchive.biosciencedbc.jp/update_histories/180)

Attribution: BodyParts3D, © The Database Center for Life Science licensed under CC Attribution 4.0 International. The official archive specifies CC BY 4.0; old headers may be outdated. GLB output is adapted: selection, mm-to-m conversion, Z-up to Y-up, display materials and metadata. No per-object centering; the coordinate transform is (x,y,z) -> (x,z,-y)/1000. Source OBJ headers explicitly state mm and FMA IDs; sampled left humerus/brachialis have positive X, right negative X. Preserve anatomical laterality, not screen left/right.

Downloaded and CRC-validated original 11 right-side meshes plus two left-side comparison meshes from the official archive; full archive transfer timed out, so we used byte ranges. Blender 4.3.2 converted 11 right-side meshes (26,970 imported vertices and 46,390 faces), with one combined GLB (~913 KiB) and 11 individual GLBs. The verifier checks all node names, custom IDs, and exported bounds against the coordinate transform. The importer separately checks its bounds against raw OBJ vertices. This is geometry verification, not medical or biomechanical validation. Sample-input checksum differs from the full archive; individual original OBJ checksums are retained.

| Structure | FMA | source OBJ |
|---|---|---|
| Right scapula | FMA13395 | FJ3384 |
| Right humerus | FMA23130 | FJ3368 |
| Right radius | FMA23464 | FJ3349 |
| Right ulna | FMA23467 | FJ3391 |
| Right biceps short head | FMA37684 | FJ1512 |
| Right biceps long head | FMA37686 | FJ1478 |
| Right triceps medial head | FMA37695 | FJ1480 |
| Right triceps lateral head | FMA37697 | FJ1477 |
| Right triceps long head | FMA37699 | FJ1479 |
| Right brachialis | FMA37668 | FJ1486 |
| Right brachioradialis | FMA38486 | FJ1487 |

### Z-Anatomy comparison

[Blender repository](https://github.com/Z-Anatomy/Models-of-human-anatomy) publishes Z-Anatomy.zip (86,734,957 bytes), containing Startup.blend (~307 MB uncompressed), and a separate TA2.csv. The [Unity repository](https://github.com/Z-Anatomy/Unity-app_Z-Anatomy) provides muscular and skeletal FBX files, among others. [Z-LICENSE](https://docs.google.com/document/d/1peWW_7IiVgTTAwcI_auv38YSJ6qGWRuTMxzzhkRpXIk/edit) describes component terms; the README gives CC BY-SA 4.0 generally and identifies some noncommercial third-party contributions. Z-Anatomy geometry should not be relabeled as CC BY 4.0. No Z-Anatomy assets redistributed here.

Downloaded the Blender template; full opening exceeded environment memory, but bpy.data.libraries.load selectively loaded the objects, with 7,184 named objects listed overall (not all meshes). Tested exact right-side names in export_z_arm.py, exported 11 separate meshes to GLB by copying source mesh objects and retaining world transforms. Z-Anatomy uses metre-scale world coordinates already; right humerus bounds differ from BodyParts3D (Z approx 1.087–1.405 m vs 1.029–1.337 m). Do not directly overlay these distinct frames/poses. No automatic cross-catalog identifier mapping or geometric registration has been validated. Z is a potential later source, not the first source of truth.

## Next pass

The curated initial import remains the default; additional registered FMA identities can now be acquired with the additive geometry command above. Groups for whole biceps/triceps are local identifiers, not claimed FMA concepts. Add connected mobile execution and coverage views only after the workout workflow has been used and evaluated.

The dataset is a generic adult male model, not a scan of the user; mesh dimensions do not measure personal strength, muscle forces or injury risk. Workouts and biomechanical estimates are distinct records.
