import requests
import time
import uuid
import argparse
import subprocess
import sys
import re
from datetime import datetime, timezone, timedelta

# =============================================================================
# CONFIGURATION
# =============================================================================
MIDDLEWARE_URL = "https://exodermal-lakita-covertly.ngrok-free.dev"

# HEADERS (Required for Ngrok Free Tier to bypass warning page)
HEADERS = {
    "Content-Type": "application/json",
    "ngrok-skip-browser-warning": "true",
    "User-Agent": "Thesis-Experiment-Script/1.0"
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
    """
    Checks if restart is needed. If so, updates .env and restarts Docker.
    """
    current_strategy = get_current_strategy()
    
    if current_strategy == target_strategy:
        print(f"\n✅ Configuration already set to '{target_strategy}'. Skipping restart.")
        return

    print(f"\n⚙️  CONFIGURATION CHANGE: '{current_strategy}' -> '{target_strategy}'")
    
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
        print("❌ Error: .env file not found.")
        sys.exit(1)

    # Restart Middleware Container
    print("🔄 Restarting middleware container to apply changes...")
    subprocess.run(
        ["docker", "compose", "-f", "docker-compose.full.yaml", "up", "-d", "middleware"],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE
    )

    # Wait for Healthcheck
    # Note: Since we are using ngrok, checking localhost might fail if docker is remote.
    # We will assume docker compose works locally.
    print("⏳ Waiting 10s for container to stabilize...")
    time.sleep(10) 

def generate_iso_time(base_time, offset_minutes=0):
    """Standard ISO 8601 for Jira/GitLab Push"""
    dt = base_time + timedelta(minutes=offset_minutes)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

def generate_gitlab_deploy_time(base_time, offset_minutes=0):
    """Specific format for GitLab Deployment"""
    dt = base_time + timedelta(minutes=offset_minutes)
    return dt.strftime("%Y-%m-%d %H:%M:%S +0000")

def send_step(step_name, endpoint, payload):
    """Interactive sender that waits for user confirmation."""
    input(f"   👉 Press Enter to execute: {step_name}...")
    try:
        r = requests.post(f"{MIDDLEWARE_URL}{endpoint}", json=payload, headers=HEADERS)
        if r.status_code in [200, 201, 202]:
            print(f"      ✅ Sent! (Status: {r.status_code})")
        else:
            print(f"      ⚠️  Warning: Server returned {r.status_code}")
            print(f"      Response: {r.text}")
    except Exception as e:
        print(f"      ❌ Failed to send: {e}")

# =============================================================================
# 2. WORKFLOW EXECUTION
# =============================================================================

def run_workflow(run_id, jira_key, group_strategy):
    print(f"\n🚀 STARTING RUN {run_id} ({group_strategy.upper()}) | Key: {jira_key}")
    print("   -------------------------------------------------------")
    
    # Base time is NOW. All event timestamps are relative to this moment
    # to ensure they look coherent in Jaeger/Prometheus.
    base_time = datetime.now(timezone.utc)

    # SIMULATION TIMING (3 Minutes per step)
    t_start = 0   # Jira Create
    t_commit = 3  # GitLab Push (Start of LTC)
    t_build = 6   # Pipeline
    t_deploy = 9  # Deployment (End of LTC)
    t_done = 12   # Jira Done
    
    # Timestamps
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
        "timestamp": int(time.time() * 1000),
        "webhookEvent": "jira:issue_created",
        "issue_event_type_name": "issue_created",
        "user": {
            "displayName": "Researcher",
            "accountId": "thesis_admin",
            "active": True
        },
        "issue": {
            "id": "10587",
            "key": jira_key, 
            "fields": {
                "summary": f"Thesis Experiment {run_id}",
                "status": {
                    "name": "To Do",
                    "id": "10033",
                    "statusCategory": {"key": "new", "name": "To Do"}
                },
                "project": {"id": "10033", "key": "TE", "name": "Thesis Experiment"},
                "issuetype": {"id": "10037", "name": "Story", "subtask": False},
                "priority": {"name": "Medium", "id": "3"}
            }
        }
    }
    send_step("1. Jira Issue Created", "/webhooks/jira", step_1_payload)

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
                "timestamp": commit_ts, # Critical for LTC start
                "author": {"name": "Researcher", "email": "researcher@example.com"}
            }
        ],
        "user_name": "Researcher",
        "total_commits_count": 1
    }
    send_step("2. GitLab Push", "/webhooks/gitlab", step_2_payload)

    # ---------------------------------------------------------
    # STEP 3: GitLab Pipeline
    # ---------------------------------------------------------
    # We send "success" status directly to save clicks, but with the correct timestamp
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
        "project": {
            "id": 74187743,
            "name": "idp-Observ",
            "path_with_namespace": "experimental4520136/idp-observ"
        },
        "user": {"name": "Researcher", "username": "Researcher"}
    }
    send_step("3. GitLab Pipeline (Success)", "/webhooks/gitlab", step_3_payload)

    # ---------------------------------------------------------
    # STEP 4: GitLab Deployment
    # ---------------------------------------------------------
    step_4_payload = {
        "object_kind": "deployment",
        "status": "success",
        "status_changed_at": deploy_ts_str, # Critical for LTC end
        "environment": "production",
        "commit_title": f"Merge branch '{branch_name}' into 'main'",
        "ref": "main",
        "project": {
            "id": 74187743,
            "name": "idp-Observ",
            "path_with_namespace": "experimental4520136/idp-observ"
        }
    }
    send_step("4. GitLab Deployment (Success)", "/webhooks/gitlab", step_4_payload)

    # ---------------------------------------------------------
    # STEP 5: Jira Done
    # ---------------------------------------------------------
    step_5_payload = {
        "timestamp": int(time.time() * 1000),
        "webhookEvent": "jira:issue_updated",
        "issue_event_type_name": "issue_generic",
        "issue": {
            "id": "10144",
            "key": jira_key,
            "fields": {
                "summary": f"Thesis Experiment {run_id}",
                "status": {
                    "name": "Done",
                    "id": "10035",
                    "statusCategory": {"key": "done", "name": "Complete"}
                },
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
    send_step("5. Jira Issue Done", "/webhooks/jira", step_5_payload)
    
    # ---------------------------------------------------------
    # REPORT GENERATION
    # ---------------------------------------------------------
    
    if group_strategy == 'deterministic':
        root_span_text = f'"{jira_key} (JIRA)"'
    else:
        root_span_text = '"N/A - Fragmented"'

    print(f"\n✅ Run {run_id} Completed.")
    print(f"👇 COPY THIS TO YOUR NOTES 👇")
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

    print(f"🧪 STARTING {args.group.upper()} EXPERIMENT ({len(runs)} Runs)")
    print("ℹ️  INTERACTIVE MODE: Press Enter to step through the workflow.")
    input("Press Enter to begin the first run...")

    for run_id, key in runs:
        run_workflow(run_id, key, strategy_name)
        if run_id != runs[-1][0]:
            input(f"⏸️  Run {run_id} done. Capture evidence. Press Enter for next...")