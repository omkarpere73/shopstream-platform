# Weekly log

## Week 1 (2026-10-23 onwards)

Goal: design and foundation. Repo, planning setup, GCP guardrails, design doc.

Done:
- Repo skeleton, Makefile, lint config, PR template and ADR template merged to main
- GitHub project board with 8 epics and 7 stories (F-1 to F-7)
- GCP account with free trial; projects `shopstream-dev` and `shopstream-prod`
- Budgets: `budget-dev` and `budget-prod`, alerts at 50/80/100%
- Branch protection proven: a direct push to `main` was rejected by the server
  (evidence: [rejection screenshot](evidence/branch-protection-rejection.png))
- Design doc sections 1 to 4 merged (PR #16 for sections 1 and 2, PR #22 for section 4)
- Architecture diagram pass 1 (streaming path) merged; pass 2 merged later (PR #52, ticket #27)
- Terraform state buckets for dev and prod
- Terraform skeleton for dev and prod (PR #24): own state bucket per env, google provider pinned to ~> 7.0, fmt, validate and plan pass
- Region check for asia-south1 (PR #26, issue #25), recorded in design doc section 4.5
- Board cleanup: #13 reopened because ADRs are not written, #27 created for diagram pass 2
- Squash-only merge setting applied on 26 Oct (see correction in the PR #16 incident)
- Self-review comments added to PRs #24 and #26
- ADRs 001 to 008 written and accepted (PRs #38 to #45); issue #13 closed; design doc section 6 index updated
- Design doc sections 5 to 8 merged (PRs #34 to #37)
- Budget alerts confirmed in the billing console for both projects (27 Oct)
- First Terraform resources in dev (issue #48, PR #49): modules storage, bigquery and iam; 9 resources in asia-south1 (2 buckets, 3 datasets, 1 service account, 3 API enablements); checked with gcloud and bq; the second plan said No changes
- `make teardown-dev` (scripts/teardown-dev.sh): dev only, refuses if TF_VAR_ or tfvars could override the project; refused a fake override in a test; destroyed 9 and re-applied 9 from empty; the state bucket and the 3 enabled APIs were untouched
- Architecture diagram pass 2 (PR #52, issue #27): CDC, FX batch, BigQuery, dbt, Composer and serving; 14 new boxes and arrows 8 to 24 are listed in design doc section 4.6; arrows 14 and 17 are undecided on purpose (open questions 1 and 10)
- Week 1 close-out check (read-only, right after PR #52): 8 open issues (the epics), 9 files in docs/adr (template plus 8 ADRs), 0 rows still saying Not written in the design doc, 9 resources in the dev state, second plan exit code 0 (No changes), labels env, owner and project seen on a bucket and a dataset in the cloud. The Week 1 deliverables are done.

Broke and how I fixed it:
- Labelled the wrong GCP project (`My First Project`) on the first attempt. Fixed by
  checking the project picker before every save. Prevention: labels will come from
  Terraform, not the console.
- Not a failure, but two surprises in #48: a bucket showed an extra label key `goog-terraform-provisioned` that I did not set (the provider adds it; not verified in the docs), and `bq ls --format=csv` printed nothing although the 3 datasets existed (cause not verified; plain `bq ls` listed them). Prevention: check the real cloud after apply, not only the plan.

### Incident: test commit leaked into PR #16
- What happened: an empty test commit was already on local main when I created the
  feature branch, so it travelled into the PR and landed in main's history.
- Detection: the PR commit list showed 3 commits instead of 2; `git log --graph` confirmed it.
- Root cause: I branched without reading `git status`, which said "ahead of origin/main by 1".
- Impact: one empty commit in history. No functional impact.
- Fix (planned): allow squash merges only.
- Correction (26 Oct): this fix was NOT applied at the time. The repo allowed merge, squash and rebase until 26 Oct, so PRs #20 to #26 used merge commits.
- Squash-only is now set in repo settings and verified with the GitHub API.
- Prevention: run `git status` before branching. Run protection tests only after a merge,
  and print `git branch --show-current` first.

### Incident: could not resolve host github.com on first push of F-7
- What happened: the first `git push` of the Terraform skeleton branch failed with `Could not resolve host: github.com`.
- Detection: the error printed in the terminal.
- Root cause: not diagnosed.
- Impact: none. The push worked on retry.
- Prevention: if it repeats, note the time, then check network and DNS before retrying.

### Incident: ticket numbering drift
- What happened: board labels (F-n) did not match the GitHub issue numbers used in commits and PRs.
- Detection: while updating status I found #13 (ADRs) in Done with no ADRs written, and #12 (diagram) in Done with pass 2 not drawn.
- Root cause: two numbering schemes, and tickets closed before their acceptance criteria were met.
- Impact: the board showed work as done that was not. No code impact.
- Fix: renamed #13, #14 and #15; reopened #13 and moved it to Backlog; kept #12 closed because pass 1 shipped; created #27 for diagram pass 2.
- Prevention: commits and PRs reference the issue number (#N); F-n is only a label. Close a ticket only when its acceptance criteria are met.

### Incident: zsh glob error stopped a command chain
- What happened: a chained command with grep --include=*.md printed `zsh: no matches found` and the rest of the chain did not run.
- Detection: the error printed in the terminal and the later sections of the output were missing.
- Root cause: zsh expanded the unquoted *.md before grep ran, found no file, and stopped. The command was written by my mentor.
- Impact: none. One extra step; the branch had already been created correctly.
- Prevention: quote glob patterns (--include='*.md'); use ; instead of && in read-only chains so one empty result cannot stop the rest.

Decisions made (link ADR):
- Repo is public so rulesets are enforced (they need a paid plan on private repos).
- Squash merge only, to keep one commit per PR on main.
- Per-project budgets. Alerts only notify, so the trial credit plus a teardown script
  are the real cost protection.
- ADRs 001 to 008 written and accepted: docs/adr/ (index in design doc section 6).
- Composer 3, created only for sessions (ADR-005). Open question 6 is partly answered; the Mumbai INR price is still unread.
- Dead-letter sink is a GCS path (ADR-008). Alert threshold and retention are TBD until measured.
- Open design question: Datastream merge mode keeps current state only, so CDC Bronze is not append-only (ADR-003, ADR-006). Decide in Week 4 and Week 5 using SCD2 and GDPR needs.
- Risk: Bronze holds raw PII and the guide tags only Silver and Gold. Limit Bronze access to pipeline_sa; check in Week 6.
- Drift: Google renamed Dataproc, and the Composer pricing page now says Managed Service for Apache Airflow (Gen 2 and Gen 3).
- force_destroy and delete_contents_on_destroy are true in dev only, so teardown works on non-empty buckets and datasets. Prod must set both to false when it is wired in Week 7.
- disable_on_destroy = false on the API enablements, so a destroy never switches off APIs that the state bucket also uses.

Metrics captured:
- Free trial credit: INR 28,796.63
- Trial expiry: about 21 Jan 2027 (confirm exact date in Billing)
- Budgets: dev INR 1,500 per month, prod INR 500 per month (provisional until cost model)

Next week:
- Week 1 is closed. The open items are in the Week 2 section below (INR cost model and the rest).

## Week 2 (started late October 2026)

Goal: sources and batch ingestion. Event simulator with a ground-truth log first (guide sections 8.1 and 18).

Done:
- Simulator part 1 (PR #54, issue #53): pure event builder with a fixed seed, UUID event_id and UTC times; 13 tests
- Simulator part 2 (PR #56, issue #55): send plan with duplicate, late, very late and malformed events, and one ground-truth log line per send
- Simulator part 3 (PR #58, issue #57): command-line runner that writes sends.jsonl and ground_truth.jsonl; it refuses to overwrite without --force; 11 tests
- Real run (seed 7, 1000 events, temporary folder outside the repo): 1019 sends in both files with equal line counts; the non-duplicate kinds add up to 1000 (valid 964, late 24, very_late 5, malformed 7) and there are 19 duplicates; sends.jsonl has no kind field; a rerun with --force gave identical SHA-256 checksums
- 39 simulator tests pass on main (2 Dec 2026)

### Gap: project paused for about one month
- What happened: I did not work on the project from about 28 Oct to 2 Dec 2026.
- State at the pause: simulator part 3 was written but not committed (two untracked files on branch feature/57-simulator-runner-files, issue #57 open). Nothing was lost.
- Restart check (2 Dec, read-only): the GitHub login, the gcloud login and ADC all worked; I read the repo state and the open issues; 39 tests passed.
- Impact: my notes say the free trial ends about 21 Jan 2027 (not confirmed in Billing yet), about 7 weeks away, and the guide plan has about 7 weeks left (rest of Week 2, then Weeks 3 to 8).
- Working time from now: about 4 hours per day (days per week not fixed yet). Re-planning Weeks 3 to 8 against the trial end date is the next planning step.
- Prevention: at the end of every session, commit work in progress to its branch and push it, even if it is unfinished.

Decisions made:
- Default fate rates: malformed 0.5 percent, late 3 percent, very late 0.5 percent (extra, for the 15 minutes late drill), duplicate 1.5 percent. Late and duplicate are inside the guide ranges (2 to 5 and 1 to 2 percent).
- The default start time is fixed (2026-10-27T10:00:00Z), so the real clock never changes the output and the same arguments give byte-identical files.
- sends.jsonl hides the fate (kind). Only ground_truth.jsonl has it, because a real sender never knows its own fate.
- The Week 3 accounting check counts log lines, not event IDs, because a broken message may have no readable event_id.

Metrics captured:
- Simulator tests: 39 passed on main (2 Dec 2026).
- Real run, seed 7 and 1000 events: 1019 sends (964 valid, 24 late, 5 very late, 7 malformed, 19 duplicates).
- Billing check (credit left, exact trial end date, cost of the last 30 days): not read yet, TBD.
- Trial expiry: about 21 Jan 2027 (confirm exact date in Billing).

Next:
- Billing check in the console, before any paid resource is created
- Re-plan Weeks 3 to 8 against the trial end date (cut order from the guide: Dataplex extras, Looker polish, Debezium; never cut tests, CI/CD, runbook or failure drills)
- INR cost model (open question 9)
- Pin tool versions (ruff, black, pytest) in the repo so CI can rebuild .venv
- Design doc: re-check the small section 1 gaps (not re-checked yet)
- Simulator: pacing against a real clock and burst mode, as separate tickets
- Postgres order generator, then the FX rates DAG on local Docker Airflow (match the Composer Airflow version) and the FX data contract

## Week 2 close-out (4 Dec 2026)

Goal: finish sources and batch ingestion, then re-plan the rest of the project against the trial end date.

Done:
- Postgres order generator (PR #62, issue #61): pure, seeded, customers and orders only; status moves forward only; a customer is deleted only if they have no orders; 11 tests
- Change-log runner (PR #64, issue #63): writes changes.jsonl with sorted keys, refuses to overwrite without --force; 7 tests
- FX rates pipeline and DAG on local Docker Airflow 2.11.1 (PR #66, issue #65): validate before write, atomic write, idempotent per date folder; DAG run once against the real API for 2026-12-02 (SUCCESS); DAG is paused
- FX data contract (PR #68, issue #67): contracts/fx_rates.yaml plus a test that compares it with the code; 5 tests
- Scope re-plan written down in ADR 009 (this PR)

Broke and how I fixed it:
- The FX rate for 2026-12-02 changed once between two fetches about 17 hours apart (INR 92.6 to 92.63). Cause not verified. Recorded in the FX contract as "past dates may be restated". Follow-up idea (not a ticket): land raw.json with a fetched_at time and let backfills replay the landed file.
- import airflow succeeded on my Mac without Airflow installed, because the repo's own airflow/ folder is a namespace package. Check airflow.models instead. The 4 DAG import tests are skipped on the Mac and passed inside the Airflow 2.11.1 container; CI will run them in Block 4.
- A mentor command block broke because a code fence was nested inside a heredoc. Prevention: no nested fences in copy-paste blocks.
- Docker Desktop was not running on 4 Dec, so the local Airflow database volume was not deleted. Harmless; delete it the next time Docker is up.

Decisions made (link ADR):
- Lean scope, deviations from the guide, dashboard owner split, prod split, option B as an unpriced wish: docs/adr/009-lean-scope-and-guide-deviations.md
- Working time: about 4 hours per day, 6 days per week (about 24 hours per week)

Metrics captured:
- Tests on main after PR #68: 89 passed, 1 skipped (the skip is the Airflow import test)
- Order change log, seed 7, 500 changes: customers.delete 31, customers.insert 92, customers.update 51, orders.insert 144, orders.update 182; identical SHA-256 on rerun (1ec0662de2bd0133953fff34416d42bf32443c975baac4182fe9c25a54f1f67a)
- Billing, read from a screenshot on 3 Dec 2026: credit INR 28,796.63 of INR 28,797; 49 days remaining; cost 1 to 3 Dec INR 0.00; forecast INR 0.00
- Billing on 4 Dec: not read yet, TBD
- Trial expiry: about 21 Jan 2027 (not an exact date)

Next week:
- Read the official INR prices (Mumbai) before any paid resource; then Block 2: Pub/Sub with Terraform, Spark streaming job, dead letter, Bronze and Silver Iceberg, restart test

## Week 3 (started 7 Dec 2026)

Goal: the streaming path. Local first (free), then the cloud.

Done:
- Pure parse, validate and dead-letter functions (PR #74, issue #73); 14 tests, one of them checks the validator against the simulator's own labels on all 1019 sends
- Clickstream data contract and its test (PR #76, issue #75)
- Validator wrapped for Spark, valid and dead-letter DataFrames, accounting rule proven on a real DataFrame (PR #78, issue #77); local Spark test setup with Spark 4.1.2, JDK 21 and Python 3.12, chosen from the Dataproc image 3.0 release table
- Pub/Sub module, dead-letter and checkpoint buckets in Terraform (PR #80, issue #79)
- ADR 010 for the Pub/Sub connector choice (PR #82, issue #81)
- Local streaming job with idempotent batch writes and a restart test (PR #84, issue #83)
- Pub/Sub topic, subscription and 2 buckets applied in dev (issue #85, no code change): plan 5 to add, 0 to change, 0 to destroy; verified in the cloud; a test message was published and pulled; second plan exit code 0
- Connector spike on a local emulator passed (see the ADR 010 amendment); pinned version 1.0.1

Broke and how I fixed it:
- Homebrew's python3.12 failed to build a venv (its pyexpat module could not load a symbol from macOS libexpat). Cause not verified. I used the python.org Python 3.12.7 instead.
- Connector 1.0.0 for _2.13 was not found on Maven Central. I read the version list from Maven Central's metadata file and used that version.
- My mentor said a pull would return 0 messages after the run; it returned 5 (capped at 5). Treated as an open measurement, not a pass.
- brew install of openjdk@21 also upgraded 8 shared libraries and ran cleanup; my mentor had not warned me. My main .venv still passed all tests afterwards.

Decisions made (link ADR):
- Local Spark tests run on the same versions as the cluster image (docs/local-spark.md)
- No Pub/Sub topic schema, so malformed test messages reach Spark
- Connector choice, GPL-3.0 accepted for private use, time-box: docs/adr/010-pubsub-spark-connector.md
- Price gate dropped, time over credit: docs/adr/009-lean-scope-and-guide-deviations.md (amendment)

Metrics captured:
- Tests on main after PR #84: 110 passed, 8 skipped (the Spark tests skip in the main .venv)
- Spark tests: 7 passed in 19.93s (Spark 4.1.2, JDK 21, Python 3.12.7)
- Terraform apply and checks in dev: the whole block took 1m 42s
- Connector spike, one batch of 42 messages: 40 valid, 2 dead letter; the run took 2m 12s including the first download of 54 jars (about 40 MB)
- Billing on 8 Dec: not read yet, TBD

Next:
- Switch the streaming job to the Pub/Sub source (one function) and add dedupe with the 10-minute watermark
- First Dataproc cluster run with the connector, then the Iceberg write
- Close issue #85 on GitHub (it has no PR) (done; confirmed closed on 10 Dec)

Week 3 (continued), 8-9 Dec 2026: ticket M and ticket #90

Goal:
- Prove the Pub/Sub source end to end, then dedupe across batches

Done:
- Pub/Sub source and entry point (ticket M); dedupe on event_id with a 10-minute watermark (#90)
- Measured the connector's ack behaviour on the local emulator (below)

Broke and how I fixed it:
- Ticket M: the first emulator run failed inside foreachBatch because the Python workers could not
  import spark_validation. PYTHONPATH and PYSPARK_PYTHON were not set (conftest.py sets them for
  tests only). Detection: my tail -15 hid the cause. Fix: set both and save the full log. Contributing
  factor: pipefail plus a pipe to tail skipped cleanup and left the emulator container running.
  Prevention: on Dataproc ship the streaming folder explicitly, do not rely on the environment.
- Live mode: with the default gather mode the job produced no batch in 90 s (lastProgress stuck at
  batch 0, 0 rows, no exception). Cause: not verified. gatherMode=immediate fixed it. I had assumed
  live mode worked because --once worked. Prevention: prove each trigger mode before building on it.
- Acks: I wrote that afterCommit means no loss, from the option name. Measured: a --once run acks
  nothing with afterCommit (5 then 10 unacked), afterCheckpoint and early ack everything. Live with
  immediate: batches of 5 and 5, and the last 5 stayed unacked at stop. Why: not verified.

Decisions made (link ADR):
- Dedupe in the stream on event_id, watermark on arrival time, MERGE later: docs/adr/011-streaming-dedupe.md
- Scope cut to fit 5 Jan: no buffer days, no Dataplex scans, Looker laid out by a friend, 4 drills

Metrics captured:
- Ticket M, local emulator: 42 messages gave 40 valid and 2 dead letter, 42 unacked after --once
- Ack experiment, --once with afterCommit: 15 output rows, 10 distinct event_id after 2 runs
- Billing on 9 Dec: not read yet, TBD

Next:
- Run the tests, merge #90, then the first Dataproc cluster run

Week 3 (continued), 9-10 Dec 2026: first Dataproc runs (#92, #94)

Goal:
- Run the streaming job on a real cluster, then make it fast and make the dead-letter count exact

Done:
- Dataproc module (#92, PR #93): single node n2-standard-4, image 3.0-debian13, off by default
  (streaming_cluster_enabled); it deletes itself after 1 h idle or 5 h after the plan that made it.
  pipeline-sa gets dataproc.worker (project) plus pubsub.subscriber and pubsub.viewer (subscription only)
- Publisher with a receipt file, and scripts/stream-session-dev.sh: cluster on from a checked plan,
  publish, run once, copy the output, cluster off (also by trap on any failure), count locally
- The connector works on Dataproc; valid counts reconciled on the first successful run
- #94 (PR #95): explicit shuffle partitions, one BATCH_STATS line per batch, message_id carried into
  the output and used to dedupe dead-letter rows, live progress in the session script

Broke and how I fixed it:

Postmortem: PERMISSION_DENIED on the subscription (run-20261210T072921Z)
- What happened: the first cluster run failed at start: subscription "not found or not accessible".
- Detection: the session script's error grep printed the cause.
- Root cause: pubsub.subscriber has only pubsub.subscriptions.consume. The connector also reads the
  subscription itself (pubsub.subscriptions.get, part of pubsub.viewer). My mentor had flagged this
  as not verified but did not check it before the run.
- Impact: about 6 minutes of cluster time; the trap destroyed the cluster.
- Fix: pubsub.viewer on the one subscription (#92).
- Prevention: before a cluster run, compare each API call the job makes with
  gcloud iam roles describe. Testing as the service account needs serviceAccountTokenCreator,
  which my user does not have (measured: Owner alone could not impersonate).

Postmortem: the run that looked frozen (run-20261210T074051Z)
- What happened: no terminal output for about 25 minutes after the job was submitted.
- Detection: I asked; a read-only check showed the job RUNNING and output already in GCS.
- Root cause: the script sent all job output to a file, so a slow job and a hung job looked the same.
  My mentor first blamed gatherMode; the log disproved it (the source stopped by itself).
- Impact: time and worry; no data problem.
- Fix: async submit with progress every 30 s (#94).
- Prevention: every long step prints progress.

Postmortem: slow micro-batches and doubled dead letters (run-20261210T074051Z)
- What happened: the job took 3136 s for 1019 messages, about 600 s per micro-batch, and wrote
  14 dead-letter rows for 7 malformed messages.
- Detection: the committer stats (samples=1000) and the local count after the run.
- Root cause: the cluster default for spark.sql.shuffle.partitions was 1000 (measured in #94), so the
  stateful dedupe split about 1000 rows into 1000 partitions and every task committed small files
  and state to GCS. Batches outlived the 60 s ack deadline, Pub/Sub redelivered, dedupe removed the
  valid copies, and the malformed copies (unique keys) landed again.
- Impact: 52 minutes of cluster time for a 3-minute job; a dead-letter count that could not be trusted.
- Fix: --shuffle-partitions (default 4) set before the checkpoint's first run; dead-letter rows keyed
  on Pub/Sub message_id (#94).
- Prevention: log the partition count and the batch time on every run (BATCH_STATS).

Also: my mentor blocked the first cluster apply on a Billing screenshot, against my 8 Dec decision
(time over credit). Billing is read after the fact; it never blocks work.

Decisions made (link ADR):
- Connector verified on Dataproc, time-box closed: docs/adr/010-pubsub-spark-connector.md (amendment)
- Deadline 5 Jan, 4 drills committed, cut order: docs/adr/009-lean-scope-and-guide-deviations.md (amendment)
- Dev nodes have external IPs so --packages can reach Maven; prod would serve jars from GCS
- Known IAM gap: dataproc.worker includes storage.objects.* project-wide; a custom role is the fix (hardening)
- 4 shuffle partitions fit about 1000 messages per batch on one node; resize from measured volume
  before any load test

Metrics captured:
- Cluster creation: 231 s, 252 s and 204 s on three runs
- run-20261210T074051Z (1000 shuffle partitions): batch 0 about 600 s, job 3136 s wall clock;
  valid 993 (993 distinct event_id); dead letter 14
- run-20261210T193051Z (4 shuffle partitions): batch 0 24.9 s, batch 1 7.6 s, job 185 s wall clock
  (includes the jar download and Spark start); valid 993 (993 distinct); dead letter 7 (7 distinct
  message_id). Limit: batches beat the ack deadline, so this run probably had no redelivery; the
  message_id dedupe is proven by a unit test, not yet on the cluster
- Tests on main after PR #95: 137 passed, 13 skipped; Spark venv (Spark test files): 47 passed
- Billing on 10 Dec: not read yet, TBD

Next:
- Iceberg Bronze and Silver with MERGE on event_id; dead letters to their own bucket; the restart test
  on the cluster, which forces a redelivery and proves the message_id path there
- Read Billing (after the fact)

Week 3 (continued), 11 Dec 2026: Iceberg tables (#98)

Goal:
- Replace the Parquet folders with Iceberg Bronze, Silver and dead-letter tables, idempotent by MERGE

Done:
- streaming/iceberg_sink.py: one Hadoop catalog per layer, tables created IF NOT EXISTS and
  partitioned by day, insert-only MERGE (Bronze and dead letter on message_id, Silver on
  event_id), empty input skipped
- Stream dedupe off by default; MERGE is the guarantee (ADR-011 amendment)
- Dataproc module installs the ICEBERG optional component; count_lake.py counts the tables on
  the cluster; the session script uses a new namespace per session and compares with the
  ground truth
- scripts/spark-env.sh sets JAVA_HOME and PYSPARK_PYTHON together

Broke and how I fixed it:
- Smoke test failed with PYTHON_VERSION_MISMATCH: Spark workers started the system Python (3.14).
  My mentor's block set JAVA_HOME but not PYSPARK_PYTHON, a known mistake. Fix: spark-env.sh.
- A docstring was 101 characters; ruff stopped the block before any commit (mentor mistake).

Postmortem: Iceberg reads saw an empty table
- What happened: two Spark tests failed; Bronze read 0 rows right after the stream wrote 509.
- Detection: the restart test's first assertion.
- Root cause: the streaming query writes from a cloned session with its own Iceberg catalog;
  the test's session kept serving the table it had cached at create time.
- Also found: a third test passed on zero rows (it compared two empty counts).
- Fix: cache-enabled=false on the three catalogs; the test now asserts rows really landed.
- Prevention: every comparison test first asserts that the data it compares is not empty.

Decisions made (link ADR):
- Hadoop catalog, one writer per table, Iceberg 1.11.0, cache off: docs/adr/002-iceberg-lake-table-format.md (amendment)
- Dedupe moves into the batch MERGE: docs/adr/011-streaming-dedupe.md (amendment)

Metrics captured:
- Local smoke test: 2 MERGEs of the same 3 rows gave 3 rows and 2 snapshots (14 s)
- Cluster run run-20261211T132705Z: cluster created in 228 s with ICEBERG; one batch of 1019
  messages in 27.5 s (partitions=1); stream job 182 s and count job 92 s wall clock (both include
  Spark start and 30 s polling); Bronze 1019, Silver 993, dead letter 7, 1 snapshot per table
- Tests: main 146 passed, 16 skipped; Spark venv 59 passed
- Billing: not read yet, TBD

Next:
- Restart test on the cluster in live mode: stop the job mid-stream, restart from the same
  checkpoint, prove no loss and no duplicates (also forces a redelivery)
- 1,000 malformed events drill

## Week 3 (continued), 12 Dec 2026

**Done:** restart test and malformed drill on a Dataproc cluster in live mode (30 s trigger),
run `run-20261212T070344Z`, simulated data. Final counts matched the ground truth: Bronze 2039,
Silver 1013, dead letter 1007, no repeated keys. Cluster ready in 240 s and deleted afterwards.

### Postmortem (drill): streaming job killed

**Timeline:** published 400 events, one batch landed them. Published 300 more and killed the
Dataproc job; no batch for those had landed. Published 319 while it was down. Restarted with the
same checkpoint and namespace.

**Result:** all 1019 sends accounted for, 108 s from the kill to complete (includes publishing,
job submission and Spark start; polled every 15 s). The restarted job read 1019 rows while only
619 were missing from Bronze, so the 400 already stored were delivered again. No duplicates.

**Why redelivery happened:** the 400 were written but apparently not yet acked. This fits the
connector acking only on Spark's source commit (from its source code).

**Not proven:** a kill in the middle of a write (between the three MERGEs), and loss of a node.

**Prevention / follow-up:** keep every sink an idempotent MERGE. Check the unacked-age alert
against a quiet stream when monitoring is built.

### Postmortem (drill): 1,000 malformed events

**Timeline:** published 1,000 broken events to the running job, then 20 valid ones.

**Result:** one batch of 1,000 in 7.4 s. Dead letter ended at 1007 (7 from the plan plus 1,000).
The job stayed RUNNING and the 20 valid events reached Silver. Silver has 4 snapshots and Bronze
5: consistent with the all-malformed batch skipping the Silver write.

**Gap:** nothing alerted anyone. The dead-letter alert and its threshold are still TBD.

## CDC block start, 12 Dec 2026

**Done:** ticket #102: local Postgres 17 source (schema, change applier, check). 500 changes
from seed 7 give 61 customers and 144 orders, matched on every column, unchanged by a rerun.
Ticket #104: Terraform modules for Cloud SQL and Datastream, off by default (ADR-012).

**Checked in the docs (12 Dec 2026):** Datastream supports Postgres 10 and later; Cloud SQL
needs the cloudsql.logical_decoding flag, a publication, a replication slot and a user with
REPLICATION; merge mode keeps no change history, append-only does; the Mumbai allowlist has five
addresses; the sources disagree on reusing a deleted Cloud SQL instance name.

**Not verified:** Cloud SQL and Datastream prices in Mumbai, logical decoding on the chosen tier,
Datastream service agent access to bronze_cdc, the real CDC lag.

### Postmortem: first CDC session stopped at the source connection profile (16 Dec 2026)

**Timeline (run run-20261216T082852Z, simulated data, 455 s in total):** preflight reported ok.
Plan: 11 to add. The two APIs were enabled in 27 s. The Cloud SQL instance was ready after
4 m 1 s, then the database and both users were created. The Datastream source connection
profile failed validation with BAD_CREDENTIALS (password authentication failed for user
datastream). Teardown destroyed 8 resources and the lists afterwards were empty.

**What worked:** the plan gate, the always-run teardown, and the network path: Datastream
reached the database and got an authentication error, not a timeout, so the allowlist works.

**Cause (likely, not proven):** the profile did not depend on the user resource, so Terraform
created both at the same moment. Datastream checks the credentials when a profile is created
(the check is named VALIDATE_CONNECTIVITY), and Postgres answers "password authentication
failed" for a user that does not exist yet. I had assumed profiles were not validated.

**Also found:** the preflight said ok although two gcloud list commands had failed (APIs were
disabled): an error produced empty output and the check read it as "nothing exists". The BigQuery
destination profile took 3 m 54 s; the cause is not verified (first use of the API is a guess).

**Fix:** profiles are created together with the stream, after the users exist and after a login
test as the datastream user; the module outputs now depend on the user and the database; every
preflight check fails closed.

**Prevention:** after any "create A, then use A" step, name the dependency or split the phase.
Checks must treat a failing command as a stop.

### Postmortem: second CDC session stopped at the laptop connection (18 Dec 2026)

**Timeline (run run-20261218T175658Z, simulated data, 635 s in total):** preflight ok with no
gcloud errors. Plan: 7 to add. The Cloud SQL instance was ready after 188 s (3 m 1 s in
Terraform); the database and both users were created; the postgres password was set. My laptop
then could not connect to the instance for the whole retry window and the script stopped.
Teardown destroyed all 7 resources and the lists afterwards were empty.

**What we know:** the first session's fix removed the credentials failure from the path, but
this step was never reached before. A local check (net-check.sh) showed a stable public IPv4
address across three services and five repeats, an open outbound port 5432 to a test service,
and an IPv6 address as well. So a blocked port or a changing address look unlikely.

**What we do not know:** the actual connection error. My script sent it to /dev/null, so the
reason (timeout, rejected address, wrong password, TLS) is unknown.

**Fix:** the retry loop now prints each error, and on failure the script prints the instance's
allowlist, the user list, a plain TCP test, the current public IPv4 and the caller address
Google logged for the admin calls (that log filter is not verified).

**Prevention:** never discard the error of a step that can fail; a retry loop must show why it
retries.

### Update: free checks before the third CDC session (19 Dec 2026)

**Ruled out without spending anything:** the Python client (psycopg 3.3.10 and libpq import
cleanly from the repo venv); environment variables (all exported before the connect loop); the
password (generated once, hex only, set and exported from the same value); the log directory
(created before the redirect); the IP guard (the script rejects anything that is not a plain IPv4
address); the CIDR format (/32, validated in Terraform); ipv4_enabled = true; no SSL requirement in
Terraform; the cdc_public_ip output wiring (public_ip_address of the instance).

**Still open:** what the live instance reports. The script now prints the full ipConfiguration,
PGHOST next to the instance addresses, the Postgres server log, and can hold the instance for a
bounded window while it re-probes every 30 s.

**Prevention:** every external client dependency gets a free local preflight before any paid
resource is created. A retry loop must show why it retries.

### Postmortem: third CDC session, slot creation and teardown failed (19 Dec 2026)

**Timeline (run run-20261219T145145Z, simulated data, 355 s):** the instance was ready after
285 s and the laptop connected on the first attempt. The 500-change simulation applied and
matched the change log (35 customers, 70 orders). Slot creation then failed with "must be
superuser or replication role". Teardown failed because role datastream could not be dropped
(objects depended on it), so the instance stayed up until I deleted it by hand. Terraform
state then listed resources for a deleted instance; I backed up the state and removed them
with state rm after confirming the instance list was empty.

**Root causes:** the connecting user lacked the REPLICATION attribute (the Datastream docs say
to grant it before creating a slot); teardown tried to drop a role that had grants.

**Unexplained:** why the second session could not connect. The third connected first time, so
the earlier fix may have cured it. Not proven.

**Fixes:** the connecting user now gets REPLICATION before the grants and the slot, with a unit
test that fails if the order changes (checked by removing the line on purpose);
deletion_policy ABANDON on both Cloud SQL users, verified with a plan (7 to add), so destroying
the instance no longer tries to drop roles.

**Prevention:** follow the vendor's privilege steps in order; unit-test SQL ordering with a
fake connection; after every run list the instances and treat anything left over as an incident.

**Cost:** to be filled in from the billing report (INR, three sessions plus the leftover instance).
