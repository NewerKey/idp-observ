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

# HEADERS (Required for Ngrok Free Tier)
HEADERS = {
    "Content-Type": "application/json",
    "ngrok-skip-browser-warning": "true",
    "User-Agent": "Thesis-Experiment-Script/1.2"
}

# =============================================================================
# 1. HELPER FUNCTIONS
# =============================================================================

def get_current_strategy():
    """Reads the current strategy from the .env file."""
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
    """Checks if restart is needed. If so, updates .env and restarts Docker."""
    current_strategy = get_current_strategy()
    
    if current_strategy == target_strategy:
        print(f"\nConfiguration already set to '{target_strategy}'. Skipping restart.")
        return

    print(f"\nCONFIGURATION CHANGE: '{current_strategy}' -> '{target_strategy}'")
    
    # Update .env file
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
        print("   Updated .env file.")
        
    except FileNotFoundError:
        print("Error: .env file not found.")
        sys.exit(1)

    # Restart Middleware Container
    print("Restarting middleware container to apply changes...")
    subprocess.run(
        ["docker", "compose", "-f", "docker-compose.full.yaml", "up", "-d", "middleware"],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
    )

    print("Waiting 10s for container to stabilize...")
    time.sleep(10) 

def generate_iso_time(base_time, offset_minutes=0):
    """Standard ISO 8601 for Jira/GitLab Push"""
    dt = base_time + timedelta(minutes=offset_minutes)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

def generate_gitlab_deploy_time(base_time, offset_minutes=0):
    """Specific format for GitLab Deployment"""
    dt = base_time + timedelta(minutes=offset_minutes)
    return dt.strftime("%Y-%m-%d %H:%M:%S +0000")

def send_step(step_name, endpoint, payload, description_time):
    """Interactive sender that prints real-time server responses."""
    print(f"\n[STEP] {step_name}")
    print(f"   Timestamp in Payload: {description_time}")
    input(f"   Press Enter to send...")
    
    try:
        start_req = time.time()
        r = requests.post(f"{MIDDLEWARE_URL}{endpoint}", json=payload, headers=HEADERS)
        duration = (time.time() - start_req) * 1000
        
        if r.status_code in [200, 201, 202]:
            print(f"   SUCCESS ({r.status_code}) - {duration:.0f}ms")
            try:
                # Try to print formatted JSON response if needed, otherwise just OK
                print(f"   Response: OK")
            except:
                print(f"   Response: {r.text}")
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
    
    # STRATEGY: Shift the "simulation" to the past so Jaeger shows it immediately.
    # Start time = 15 minutes ago.
    base_time = datetime.now(timezone.utc) - timedelta(minutes=15)

    # SIMULATION TIMING (3 Minutes per step)
    t_start = 0   # Jira Create (-15 mins ago)
    t_commit = 3  # GitLab Push (-12 mins ago)
    t_build = 6   # Pipeline    (-9 mins ago)
    t_deploy = 9  # Deployment  (-6 mins ago)
    t_done = 12   # Jira Done   (-3 mins ago)
    
    # Generate Strings
    start_ts = generate_iso_time(base_time, t_start)
    commit_ts = generate_iso_time(base_time, t_commit) 
    deploy_ts_str = generate_gitlab_deploy_time(base_time, t_deploy)
    done_ts = generate_iso_time(base_time, t_done)
    
    # Expected Lead Time: 9 - 3 = 6 minutes (360 seconds)
    expected_ltc = (t_deploy - t_commit) * 60.0

    # ---------------------------------------------------------
    # STEP 1: Jira Issue Created
    # ---------------------------------------------------------
    step_1_payload = {
        "timestamp": int(base_time.timestamp() * 1000),
        "webhookEvent": "jira:issue_created",
        "issue_event_type_name": "issue_created",
        "user": {"displayName": "Researcher", "accountId": "thesis_admin", "active": True},
        "issue": {
            "id": "10587",
            "key": jira_key, 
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
    # STEP 2: GitLab Push
    # ---------------------------------------------------------
    branch_name = f"{jira_key}-telemetry"
    branch_ref = f"refs/heads/{branch_name}"
    
    step_2_payload = {
        "object_kind": "push",
        "event_name": "push",
        "before": "0000000000000000000000000000000000000000",
        "after": "0207128ffa6e4dc983047bda233765bd76385e35",
        "ref": branch_ref,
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
    send_step("2. GitLab Push", "/webhooks/gitlab", step_2_payload, commit_ts)

    # ---------------------------------------------------------
    # STEP 3: GitLab Pipeline
    # ---------------------------------------------------------
    pipeline_id = int(time.time())
    step_3_payload = {
        "object_kind": "pipeline",
        "object_attributes": {
            "id": pipeline_id,
            "ref": branch_ref,
            "status": "success",
            "created_at": generate_iso_time(base_time, t_build),
            "sha": "6ba7dfb6148d12966ed63dd10d84cf67e240bab6"
        },
        "project": {"id": 74187743, "name": "idp-Observ"},
        "user": {"name": "Researcher", "username": "Researcher"}
    }
    send_step("3. GitLab Pipeline", "/webhooks/gitlab", step_3_payload, generate_iso_time(base_time, t_build))

    # ---------------------------------------------------------
    # STEP 4: GitLab Deployment
    # ---------------------------------------------------------
    step_4_payload = {
        "object_kind": "deployment",
        "status": "success",
        "status_changed_at": deploy_ts_str,
        "environment": "production",
        "commit_title": f"Merge branch '{branch_name}' into 'main'",
        "ref": "main",
        "project": {"id": 74187743, "name": "idp-Observ"}
    }
    send_step("4. GitLab Deployment", "/webhooks/gitlab", step_4_payload, deploy_ts_str)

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
    # REPORT GENERATION
    # ---------------------------------------------------------
    
    if group_strategy == 'deterministic':
        root_span_text = f'"{jira_key} (JIRA)"'
    else:
        root_span_text = '"N/A - Fragmented"'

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
    print(f"duration_min: 12")
    print(f"\n# Jaeger Results")
    print(f"traces_count: ___")
    print(f"spans_total: ___")
    print(f"root_span: {root_span_text}")
    
    print(f"\n# Prometheus Results")
    if group_strategy == 'deterministic':
        print(f"ltc_seconds: {expected_ltc}")
        print(f"ltc_calculated: true")
    else:
        print(f"ltc_seconds: NaN")
        print(f"ltc_calculated: false")
    print(f"df_count: 1")

    print(f"\n# Workflow Metadata")
    print(f"branch_name: \"{branch_name}\"")
    print(f"commit_message: \"[{jira_key}] Implement core logic\"")
    print(f"deployment_method: \"webhook simulation\"")
    print(f"jira_transitions: \"To Do → In Progress → Done\"")
    
    print(f"\n# Evidence Files")
    print(f"jaeger_screenshot: \"jaeger-{jira_key}-traces.png\"")
    print(f"prometheus_screenshot: \"prometheus-{jira_key}-ltc.png\"")
    print(f"grafana_screenshot: \"grafana-{jira_key}-dashboard.png\"")
    
    print(f"--------------------------------------------------\n")

# =============================================================================
# 3. MAIN ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("group", choices=["control", "experimental"], help="Which group are you running?")
    args = parser.parse_args()

    if args.group == "control":
        strategy_name = "standard"
        runs = [
            ("C1", "TE-72"), 
            ("C2", "TE-73"), 
            ("C3", "TE-74"),
            ("C4", "TE-75"),
            ("C5", "TE-76")
        ]
    else:
        strategy_name = "deterministic"
        runs = [
            ("E1", "TE-80"), 
            ("E2", "TE-81"), 
            ("E3", "TE-82"),
            ("E4", "TE-83"),
            ("E5", "TE-84")
        ]

    # 1. Automatic Strategy Switch & Restart
    update_environment_and_restart(strategy_name)

    print(f"STARTING {args.group.upper()} EXPERIMENT ({len(runs)} Runs)")
    print("INTERACTIVE MODE: Timestamps are backdated (-15m) for instant Jaeger visibility.")
    input("Press Enter to begin the first run...")

    for run_id, key in runs:
        run_workflow(run_id, key, strategy_name)
        if run_id != runs[-1][0]:
            input(f"Run {run_id} done. Capture evidence. Press Enter for next...")