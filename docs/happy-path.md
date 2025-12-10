# Happy Path Workflow: Jira → GitLab → CI/CD → Deployment

This document describes the “happy path” software delivery workflow used in the Observability Thesis Experiment. It defines how work moves from a Jira issue in project **TE** through GitLab, CI/CD, and deployment, and which timestamps are used for the DORA metric **Lead Time for Changes**.

---

## 1. Systems involved

- **Jira** – project key `TE`, used to track work items (epics, stories, tasks).
- **GitLab** – hosts the `idp-observ` source repository and CI/CD pipelines.
- **GitLab CI/CD** – runs the `.gitlab-ci.yml` pipeline with stages:
  - `build` → job `build-job`
  - `test` → job `test-middleware`
  - `deploy` → job `deploy-prod`
- **Production environment** – modelled by the `deploy-prod` job targeting the `production` environment in GitLab.

Each work item is identified by a Jira key such as `TE-7`. This key is also used in Git branches and commits, and later as the basis for deterministic trace correlation (`TraceID = MD5("TE-7")`) in the Telemetry Middleware.

---

## 2. Preconditions

- Jira project **“Thesis Experiment”** with key **`TE`** exists and uses the workflow:
  - **To Do → In Progress → Done**
- GitLab project for this thesis exists and contains:
  - Branch `main`
  - A `.gitlab-ci.yml` file with `build-job`, `test-middleware`, and `deploy-prod` jobs
- Branch naming convention:
  - Feature branches start with the Jira key, e.g. `TE-7-telemetry-middleware-skeleton`

---

## 3. Step‑by‑step happy path

### Step 1 – Jira issue created

- **Actor:** Product owner or developer
- **System:** Jira (project `TE`)
- **Action:** Create a new issue, for example `TE-7`, with initial status **To Do**.
- **Data captured:**
  - `issue.key = "TE-7"`
  - `created` timestamp

### Step 2 – Work starts on the issue

- **Actor:** Developer
- **System:** Jira
- **Action:** Move the issue `TE-7` from **To Do** to **In Progress**.
- **Data captured:**
  - Timestamp of the transition **To Do → In Progress**

> **Lead Time start:** For this thesis, the first transition of a Jira issue from **To Do** to **In Progress** is treated as the start of Lead Time for Changes.

### Step 3 – Branch created in GitLab

- **Actor:** Developer (via Git)
- **System:** GitLab
- **Action:** Create a feature branch from `main` whose name starts with the Jira key, for example:

```bash
  git checkout -b TE-7-telemetry-middleware-skeleton
```

- **Data captured:**
  - Branch name containing `TE-7`

### Step 4 – Code committed and merge request created

- **Actor:** Developer (via Git)
- **System:** GitLab
- **Actions:**

1. Commit code changes on branch `TE-7-telemetry-middleware-skeleton` with commit messages including the Jira key, e.g.:

```bash
    git commit -m "TE-7 add FastAPI telemetry middleware skeleton"
```

2. Push the branch to Gitlab
3. Open a Merge Request(MR)

- **Data Captured:**
- Commit SHA(s)
- Merge Request ID
- Source branch name containing `TE-7`

### Step 5 – Merge to main and CI/CD pipeline runs

- **Trigger:** Merge Request
- **System:** GitLab CI/CD
- **Action:** Gitlab automatically starts a pipeline on `main` with stages:

1. `build` - job `build-job`
2. `test` - job `test-middleware`
3. `deploy` - job `deploy-prod`

- **Data Captured:**
- Pipeline ID
- Pipeline `status`
- Pipeline `created_at` and `finished_at` timestamps

### Step 6 – Deployment job completes successfully

- **Actor:** Gitlab Runner
- **System:** GitLab CI/CD
- **Action:** The `deploy-prod` job in the `deploy` stage completes successfully for the merge commit that delivers `TE-7`. The job is associated with the `production` environment.

- **Data Captured:**
- Job completion timestamp
- Environment name: `production`

### Step 7 – Jira issue moved to Done

- **Actor:** Developer or Product Owner
- **System:** Jira
- **Action:** After the deployment is verified, move `TE-7` from **In Progress** to **Done**.

- **Data Captured:**
- Done transition timestamp(used for board reporting and cross-checks, but not for Lead Time calculation)

---

## 4. Lead Time For Changes Definition(Thesis-specific)

For issues in project `TE`, this thesis defines **Lead Time for Changes** as:

> The elapsed time between the first transition of a Jira issue to **In Progress** and the successful completion of the `deploy-prod` job in the `production` environment for the merge commit that delivers that issue.

Formally:

- Start time

```bash
start_time = timestamp(TE-n status change from "To Do" to "In Progress")
```

- End time

```bash
end_time = timestamp(deploy-prod job succeeds for the pipeline that deploys the merge commit associated with TE-n to "production")
```

- Lead Time for Changes(LTC)

  `LTC(TE-n) = end_time - start_time `

This definition will be implemented in the Telemetry Middleware and validated by comparing automatically computed values with manual calculations using raw Jira and GitLab timestamps.

---

## 5. Telemetry Integration(Preview)

In later implementation stages:

- Jira will send `issue_created` and `issue_updated` webhooks to `POST /webhook/jira` on the Telemetry Middleware

- GitLab will send at least pipeline events (and optionally push / deployment events) to `POST /webhook/gitlab`.

- The middleware will:
  - Extract the Jira key (e.g. TE-7) from payloads.
  - Compute TraceID = MD5("TE-7") and create OpenTelemetry spans, span events, and metrics.
  - Export traces to Jaeger and metrics to Prometheus.

These unified signals will later be surfaced through Grafana and Backstage to provide workflow‑level observability and automated DORA metrics.
