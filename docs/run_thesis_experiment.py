import requests
import time
import uuid
import argparse
import subprocess
import sys
import re
import json
from datetime import datetime, timezone, timedelta

# =============================================================================
# CONFIGURATION
# =============================================================================
MIDDLEWARE_URL = "https://exodermal-lakita-covertly.ngrok-free.dev"

HEADERS = {
    "Content-Type": "application/json",
    "ngrok-skip-browser-warning": "true",
    "User-Agent": "Thesis-Experiment-Script/1.5"
}

# =============================================================================
# 1. HELPER FUNCTIONS
# =============================================================================

def get_current_strategy():
    try:
        with open(".env", "r") as f:
            content = f.read()
            match = re.search(r'^CORRELATION_STRATEGY=(.+)$', content, re.MULTILINE)
            if match:
                return match.group(1).strip()
    except FileNotFoundError:
        return None
    return None

def update_environment_and_restart(target_strategy):
    current_strategy = get_current_strategy()
    if current_strategy == target_strategy:
        print(f"\nConfiguration already set to '{target_strategy}'. Skipping restart.")
        return

    print(f"\nCONFIGURATION CHANGE: '{current_strategy}' -> '{target_strategy}'")
    new_lines = []
    try:
        with open(".env", "r") as f:
            lines = f.readlines()
        found = False
        for line in lines:
            if line.startswith("CORRELATION_STRATEGY="):
                new_lines.append(f"CORRELATION_STRATEGY={target_strategy}\n")
                found = True
            else:
                new_lines.append(line)
        if not found:
            new_lines.append(f"\nCORRELATION_STRATEGY={target_strategy}\n")
        with open(".env", "w") as f:
            f.writelines(new_lines)
    except FileNotFoundError:
        sys.exit(1)

    print("Restarting middleware container...")
    subprocess.run(["docker", "compose", "-f", "docker-compose.full.yaml", "up", "-d", "middleware"],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    print("Waiting 10s for container to stabilize...")
    time.sleep(10) 

def generate_iso_time(base_time, offset_minutes=0):
    dt = base_time + timedelta(minutes=offset_minutes)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

def generate_gitlab_deploy_time(base_time, offset_minutes=0):
    dt = base_time + timedelta(minutes=offset_minutes)
    return dt.strftime("%Y-%m-%d %H:%M:%S +0000")

def send_step(step_name, endpoint, payload, description_time):
    print(f"\n[STEP] {step_name}")
    print(f"   Payload Time: {description_time}")
    input(f"   Press Enter to send...")
    
    try:
        start_req = time.time()
        r = requests.post(f"{MIDDLEWARE_URL}{endpoint}", json=payload, headers=HEADERS)
        duration = (time.time() - start_req) * 1000
        
        if r.status_code in [200, 201, 202]:
            print(f"   SUCCESS ({r.status_code}) - {duration:.0f}ms")
            # print(f"   Response: OK") 
        else:
            print(f"   FAILED ({r.status_code})")
            print(f"   Response: {r.text}")
            
    except Exception as e:
        print(f"   Network Error: {e}")

# =============================================================================
# 2. WORKFLOW EXECUTION
# =============================================================================

def run_workflow(run_id, jira_key, group_strategy):
    print(f"\n=======================================================")
    print(f"STARTING RUN {run_id} ({group_strategy.upper()}) | Key: {jira_key}")
    print(f"=======================================================")
    
    # "Time Travel" Base Time: 15 minutes ago
    base_time = datetime.now(timezone.utc) - timedelta(minutes=15)

    # TIMELINE
    t_start = 0   # Jira Create
    t_commit = 3  # Push to Feature Branch (Lead Time Start)
    t_merge = 5   # MR Merge (Implicit)
    t_build = 6   # Main Pipeline Start
    t_deploy = 9  # Main Pipeline Deploy (Lead Time End)
    t_done = 12   # Jira Done
    
    # Timestamps
    start_ts = generate_iso_time(base_time, t_start)
    commit_ts = generate_iso_time(base_time, t_commit) 
    pipeline_ts = generate_iso_time(base_time, t_build)
    deploy_start_ts = generate_gitlab_deploy_time(base_time, t_build) # Deploy job starts inside pipeline
    deploy_end_ts = generate_gitlab_deploy_time(base_time, t_deploy)
    done_ts = generate_iso_time(base_time, t_done)
    
    expected_ltc = (t_deploy - t_commit) * 60.0
    
    # Data Simulation
    feature_branch = f"{jira_key}-telemetry"
    feature_ref = f"refs/heads/{feature_branch}"
    main_ref = "refs/heads/main"
    
    # The Merge Commit SHA on Main
    merge_commit_sha = "e856cae47faf2f109bf63702e381345b2ededacd"
    # The Merge Commit Message (CRITICAL: Contains Jira Key for linking)
    merge_message = f"Merge branch '{feature_branch}' into 'main'\n\nCloses {jira_key}"

    # ---------------------------------------------------------
    # STEP 1: Jira Issue Created
    # ---------------------------------------------------------
    step_1_payload = {
        "timestamp": int(base_time.timestamp() * 1000),
        "webhookEvent": "jira:issue_created",
        "issue_event_type_name": "issue_created",
        "user": {"displayName": "Researcher", "accountId": "thesis_admin", "active": True},
        "issue": {
            "id": "10587", "key": jira_key, 
            "fields": {
                "summary": f"Thesis Experiment {run_id}",
                "status": {"name": "To Do", "id": "10033", "statusCategory": {"key": "new", "name": "To Do"}},
                "project": {"id": "10033", "key": "TE", "name": "Thesis Experiment"},
                "issuetype": {"id": "10037", "name": "Story"},
                "priority": {"name": "Medium", "id": "3"}
            }
        }
    }
    send_step("1. Jira Issue Created", "/webhooks/jira", step_1_payload, start_ts)

    # ---------------------------------------------------------
    # STEP 2: GitLab Push (Feature Branch)
    # ---------------------------------------------------------
    step_2_payload = {
        "object_kind": "push",
        "event_name": "push",
        "before": "0000000000000000000000000000000000000000",
        "after": "0207128ffa6e4dc983047bda233765bd76385e35",
        "ref": feature_ref, # Feature Branch
        "project": {
            "id": 74187743,
            "name": "idp-Observ",
            "path_with_namespace": "experimental4520136/idp-observ",
            "web_url": "https://gitlab.com/experimental4520136/idp-observ"
        },
        "commits": [
            {
                "id": str(uuid.uuid4()).replace('-', ''),
                "message": f"[{jira_key}] Implement core logic\n",
                "title": f"[{jira_key}] Implement core logic",
                "timestamp": commit_ts, 
                "author": {"name": "Researcher", "email": "researcher@example.com"}
            }
        ],
        "user_name": "Researcher",
        "total_commits_count": 1
    }
    send_step("2. GitLab Push (Feature Branch)", "/webhooks/gitlab", step_2_payload, commit_ts)

    # ---------------------------------------------------------
    # STEP 3a: GitLab Pipeline STARTED (Main Branch)
    # ---------------------------------------------------------
    # Matches your CI Stages: build, test, deploy
    pipeline_id = 2259026417
    step_3a_payload = {
      "object_kind": "pipeline",
      "object_attributes": {
        "id": pipeline_id,
        "ref": "main", # Now running on MAIN
        "sha": merge_commit_sha,
        "status": "running",
        "created_at": pipeline_ts,
        "stages": ["build", "test", "deploy"]
      },
      "project": {"id": 74187743, "name": "idp-Observ", "path_with_namespace": "experimental4520136/idp-observ"},
      "user": {"name": "Yvette Nartey", "username": "NewerKey"},
      "commit": {
        "id": merge_commit_sha,
        "message": merge_message, # Contains TE-XX
        "timestamp": pipeline_ts,
        "author": {"name": "Yvette Nartey"}
      },
      "builds": [
        {"id": 101, "stage": "build", "name": "build-job", "status": "running", "created_at": pipeline_ts},
        {"id": 102, "stage": "test", "name": "test-middleware", "status": "created", "created_at": pipeline_ts},
        {"id": 103, "stage": "deploy", "name": "deploy-prod", "status": "created", "created_at": pipeline_ts}
      ]
    }
    send_step("3a. Pipeline STARTED (on Main)", "/webhooks/gitlab", step_3a_payload, pipeline_ts)

    # ---------------------------------------------------------
    # STEP 3b: GitLab Pipeline COMPLETED (Main Branch)
    # ---------------------------------------------------------
    pipeline_finish_ts = generate_iso_time(base_time, t_deploy)
    
    step_3b_payload = {
      "object_kind": "pipeline",
      "object_attributes": {
        "id": pipeline_id,
        "ref": "main",
        "sha": merge_commit_sha,
        "status": "success",
        "created_at": pipeline_ts,
        "finished_at": pipeline_finish_ts,
        "stages": ["build", "test", "deploy"]
      },
      "project": {"id": 74187743, "name": "idp-Observ", "path_with_namespace": "experimental4520136/idp-observ"},
      "user": {"name": "Yvette Nartey", "username": "NewerKey"},
      "commit": {
        "id": merge_commit_sha,
        "message": merge_message,
        "timestamp": pipeline_ts,
        "author": {"name": "Yvette Nartey"}
      },
      "builds": [
        {"id": 101, "stage": "build", "name": "build-job", "status": "success", "finished_at": pipeline_finish_ts},
        {"id": 102, "stage": "test", "name": "test-middleware", "status": "success", "finished_at": pipeline_finish_ts},
        # Crucial: deploy-prod job was successful
        {"id": 103, "stage": "deploy", "name": "deploy-prod", "status": "success", "finished_at": pipeline_finish_ts}
      ]
    }
    send_step("3b. Pipeline COMPLETED (on Main)", "/webhooks/gitlab", step_3b_payload, pipeline_finish_ts)

    # ---------------------------------------------------------
    # STEP 4a: Deployment STARTED
    # ---------------------------------------------------------
    step_4a_payload = {
        "object_kind": "deployment",
        "status": "running",
        "status_changed_at": deploy_start_ts,
        "environment": "production",
        "commit_title": merge_message, # Matches Step 3 Commit
        "ref": "main",
        "project": {"id": 74187743, "name": "idp-Observ"}
    }
    send_step("4a. Deployment STARTED", "/webhooks/gitlab", step_4a_payload, deploy_start_ts)

    # ---------------------------------------------------------
    # STEP 4b: Deployment SUCCESS
    # ---------------------------------------------------------
    step_4b_payload = {
        "object_kind": "deployment",
        "status": "success",
        "status_changed_at": deploy_end_ts,
        "environment": "production",
        "commit_title": merge_message,
        "ref": "main",
        "project": {"id": 74187743, "name": "idp-Observ"}
    }
    send_step("4b. Deployment SUCCESS", "/webhooks/gitlab", step_4b_payload, deploy_end_ts)

    # ---------------------------------------------------------
    # STEP 5: Jira Done
    # ---------------------------------------------------------
    step_5_payload = {
        "timestamp": int((base_time + timedelta(minutes=t_done)).timestamp() * 1000),
        "webhookEvent": "jira:issue_updated",
        "issue_event_type_name": "issue_generic",
        "issue": {
            "id": "10144",
            "key": jira_key,
            "fields": {
                "summary": f"Thesis Experiment {run_id}",
                "status": {"name": "Done", "id": "10035", "statusCategory": {"key": "done", "name": "Complete"}},
                "project": {"key": "TE", "name": "Thesis Experiment"},
                "resolutiondate": done_ts
            }
        },
        "changelog": {
            "id": "11070",
            "items": [{
                "field": "status",
                "fieldtype": "jira",
                "from": "10034", "fromString": "In Progress",
                "to": "10035", "toString": "Done"
            }]
        }
    }
    send_step("5. Jira Issue Done", "/webhooks/jira", step_5_payload, done_ts)
    
    # ---------------------------------------------------------
    # REPORT
    # ---------------------------------------------------------
    root_span_text = f'"{jira_key} (JIRA)"' if group_strategy == 'deterministic' else '"N/A - Fragmented"'
    
    print(f"\n=======================================================")
    print(f"Run {run_id} Completed.")
    print(f"=======================================================")
    print(f"COPY THIS TO YOUR NOTES")
    print(f"run_id: {run_id}")
    print(f"jira_key: {jira_key}")
    print(f"strategy: {group_strategy}")
    print(f"execution_date: {datetime.now().strftime('%Y-%m-%d')}")
    print(f"start_time: \"{start_ts}\"")
    print(f"end_time: \"{done_ts}\"")
    print(f"\n# Jaeger Results")
    print(f"root_span: {root_span_text}")
    print(f"\n# Prometheus Results")
    if group_strategy == 'deterministic':
        print(f"ltc_seconds: {expected_ltc}")
    else:
        print(f"ltc_seconds: NaN")
    print(f"--------------------------------------------------\n")

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("group", choices=["control", "experimental"], help="Which group are you running?")
    args = parser.parse_args()

    if args.group == "control":
        strategy_name = "standard"
        runs = [("C1", "TE-72"), ("C2", "TE-73"), ("C3", "TE-74"), ("C4", "TE-75"), ("C5", "TE-76")]
    else:
        strategy_name = "deterministic"
        runs = [("E1", "TE-80"), ("E2", "TE-81"), ("E3", "TE-82"), ("E4", "TE-83"), ("E5", "TE-84")]

    update_environment_and_restart(strategy_name)

    print(f"STARTING {args.group.upper()} EXPERIMENT ({len(runs)} Runs)")
    print("INTERACTIVE MODE: Timestamps backdated (-15m).")
    input("Press Enter to begin the first run...")

    for run_id, key in runs:
        run_workflow(run_id, key, strategy_name)
        if run_id != runs[-1][0]:
            input(f"Run {run_id} done. Press Enter for next...")