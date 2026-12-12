# ShopStream runbook

Operational procedures for the platform. Every alert gets an entry here before its ticket closes (definition of done).

## Contents

- Bootstrap: Terraform state buckets

---

## Bootstrap: Terraform state buckets

**Status:** done on 2026-10-24. This is the one deliberate manual step in the project. Everything after it is Terraform and CI/CD.

### Why it is manual

Terraform stores its state in a GCS bucket, and that bucket must exist before Terraform can use it. So the two state buckets were created once with gcloud.

### What was created

| Environment | Project | Bucket | Region |
|---|---|---|---|
| dev | shopstream-dev | gs://shopstream-dev-tfstate-14a27a | asia-south1 |
| prod | shopstream-prod | gs://shopstream-prod-tfstate-14a27a | asia-south1 |

Settings on both: uniform bucket-level access on, public access prevention enforced, object versioning on. Labels: env, owner, project.

### Commands used

The create command in the installed gcloud version did not accept versioning or labels, so each bucket took two commands. Run once per environment (ENV is dev or prod):

```
gcloud storage buckets create gs://shopstream-${ENV}-tfstate-14a27a --project=shopstream-${ENV} --location=asia-south1 --uniform-bucket-level-access --public-access-prevention
gcloud storage buckets update gs://shopstream-${ENV}-tfstate-14a27a --project=shopstream-${ENV} --versioning --update-labels=env=${ENV},owner=omkar,project=shopstream
```

### How to verify

```
gcloud storage buckets describe gs://shopstream-dev-tfstate-14a27a --project=shopstream-dev --format="yaml(name,location,labels,uniform_bucket_level_access,public_access_prevention,versioning_enabled)"
gcloud storage buckets describe gs://shopstream-prod-tfstate-14a27a --project=shopstream-prod --format="yaml(name,location,labels,uniform_bucket_level_access,public_access_prevention,versioning_enabled)"
```

Expected on both: public_access_prevention enforced, uniform_bucket_level_access true, versioning_enabled true, location ASIA-SOUTH1.

### Rules

- **Never include these buckets in teardown.** Deleting them makes Terraform lose track of what it manages.
- Cost is effectively zero (a few KB of state).
- Each environment has its own state bucket, so a dev mistake cannot touch prod state.
- If a state file is overwritten or deleted by mistake, restore a previous object version from the bucket.

### If you need to recreate them

Bucket names are global. If a name is ever lost, pick a new suffix, update the Terraform backend config in the same pull request, and record the change here.

## Streaming job stopped or not running (ticket #100)

**Means:** no new rows reach Bronze or Silver. Published messages wait in the subscription,
within its retention period.

**Detect:** by hand for now; the alert is not built yet.
`gcloud dataproc jobs list --project=shopstream-dev --region=asia-south1 --state-filter=active`

**Diagnose:** read the driver log of the last job (`gcloud dataproc jobs wait JOB_ID`) for
Traceback or Exception lines. Check that the cluster still exists.

**Safe fix:** submit `streaming/run_pubsub_job.py` again with the SAME `--checkpoint` and
`--namespace`, without `--once`. Never delete or share a checkpoint. Never run two writers on
the same tables. The session script has no resume mode: the submit flags are in `start_stream`
in `scripts/stream-session-dev.sh`.

**Verify:** `streaming/count_lake.py`: each table's row count equals its distinct-key count.

**Expect:** redelivered messages after a restart. The MERGE keys absorb them.

**Watch out:** the connector acks a batch when Spark commits it to the source, which can be
only when the next batch is built (from reading the 1.0.1 source). On a quiet stream the last
batch may stay unacked, so an "oldest unacked age" alert could fire while nothing is wrong.
Not measured yet.

## Dead-letter rows rising (ticket #100)

**Means:** the producer is sending events that fail parsing or validation. The job keeps running.

**Detect:** by hand for now; the alert and its threshold are TBD.

**Diagnose:** group `events_invalid` by `error_reason` and look at a few `raw_payload` values
(raw payloads may hold PII).

**Safe fix:** fix the producer. Do not delete the dead-letter rows. No replay tool exists yet.
