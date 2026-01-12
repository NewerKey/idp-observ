# Module for file saving and input validation

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple

logger = logging.getLogger(__name__)


# Directory for saving payloads (for debugging/analysis)
PAYLOAD_DIR = Path("captured_payloads")
PAYLOAD_DIR.mkdir(exist_ok=True)


def save_payload(source: str, payload: dict) -> str:
    """Save webhook payload to file for debugging."""
    try:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        filename = f"{source}_{timestamp}.json"
        filepath = PAYLOAD_DIR / filename
        
        with open(filepath, "w") as f:
            json.dump(payload, f, indent=2, default=str)
        
        return filename
    except Exception as e:
        logger.warning(f"Failed to save payload: {e}")
        return "save_failed"

def validate_jira_payload(payload: dict) -> Tuple[bool, Optional[str]]:
    if not isinstance(payload, dict):
        return False, "Payload must be a JSON object"
    if "issue" not in payload:
        return False, "Missing required field: issue"
    return True, None

def validate_gitlab_payload(payload: dict) -> Tuple[bool, Optional[str]]:
    if not isinstance(payload, dict):
        return False, "Payload must be a JSON object"
    # Basic check for GitLab event markers
    if "object_kind" not in payload and "event_type" not in payload:
        return False, "Missing required field: object_kind or event_type"
    return True, None