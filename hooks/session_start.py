#!/usr/bin/env python3
"""
Session Start Hook

Author: David Sienkowski
GitHub: https://github.com/davesienkowski

Runs when a new Claude Code session begins.
Initializes GSD logging infrastructure and captures session metadata.
"""

import json
import sys
import os
import uuid
from pathlib import Path
from datetime import datetime, timezone

# Add hooks directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gsd_logger import get_logger, GSDContext, reset_logger


def get_gsd_version() -> str:
    """Read GSD version from package.json if available."""
    try:
        # Try local installation first
        pkg_paths = [
            Path(".gsd/package.json"),
            Path(".claude/package.json"),
            Path("node_modules/get-shit-done-cc/package.json"),
        ]
        
        for pkg_path in pkg_paths:
            if pkg_path.exists():
                with open(pkg_path) as f:
                    data = json.load(f)
                    return data.get("version", "unknown")
    except (json.JSONDecodeError, OSError):
        pass
    
    return "unknown"


def get_project_info() -> dict:
    """Gather project information for session context."""
    info = {
        "working_directory": os.getcwd(),
        "project_name": Path(os.getcwd()).name,
    }
    
    # Check for GSD project indicators
    gsd_indicators = [
        Path(".gsd"),
        Path(".planning"),
        Path("ROADMAP.md"),
        Path("REQUIREMENTS.md"),
    ]
    
    info["is_gsd_project"] = any(p.exists() for p in gsd_indicators)
    
    # Check for existing milestones/phases
    planning_dir = Path(".planning")
    if planning_dir.exists():
        milestones = [d.name for d in planning_dir.iterdir() if d.is_dir() and d.name.startswith("milestone-")]
        info["existing_milestones"] = len(milestones)
        
        # Find current milestone
        if milestones:
            info["current_milestone"] = sorted(milestones)[-1]
    
    # Check for git info
    git_dir = Path(".git")
    if git_dir.exists():
        info["is_git_repo"] = True
        
        # Try to get current branch
        try:
            head_file = git_dir / "HEAD"
            if head_file.exists():
                content = head_file.read_text().strip()
                if content.startswith("ref: refs/heads/"):
                    info["git_branch"] = content.replace("ref: refs/heads/", "")
        except OSError:
            pass
    
    return info


def get_environment_info() -> dict:
    """Gather environment information."""
    import platform
    
    return {
        "python_version": platform.python_version(),
        "platform": platform.system(),
        "platform_version": platform.version(),
        "machine": platform.machine(),
    }


def main():
    """Main hook execution."""
    try:
        # Read hook input from stdin
        input_data = sys.stdin.read()
        hook_input = json.loads(input_data) if input_data.strip() else {}
    except json.JSONDecodeError:
        hook_input = {}
    
    # Generate new session ID
    session_id = f"sess_{uuid.uuid4().hex[:12]}"
    trace_id = f"trace_{uuid.uuid4().hex[:16]}"
    
    # Set environment variables for other hooks
    os.environ["GSD_SESSION_ID"] = session_id
    os.environ["GSD_TRACE_ID"] = trace_id
    os.environ["GSD_SESSION_START"] = datetime.now(timezone.utc).isoformat()
    
    # Reset logger to use new session
    reset_logger()
    
    # Initialize fresh context
    context = GSDContext()
    context.save()
    
    # Initialize logger
    logger = get_logger()
    
    # Gather metadata
    project_info = get_project_info()
    env_info = get_environment_info()
    
    # Log session start
    event = logger.log_session_start({
        "session_id": session_id,
        "trace_id": trace_id,
        "gsd_version": get_gsd_version(),
        "claude_code_version": hook_input.get("claude_code_version"),
        "project": project_info,
        "environment": env_info,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })
    
    # Create session directory
    session_dir = Path(".gsd/logs/sessions")
    session_dir.mkdir(parents=True, exist_ok=True)
    
    # Write session metadata file
    metadata_file = session_dir / f"{session_id}.meta.json"
    metadata = {
        "session_id": session_id,
        "trace_id": trace_id,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "project": project_info,
        "environment": env_info,
        "gsd_version": get_gsd_version(),
    }
    
    with open(metadata_file, 'w') as f:
        json.dump(metadata, f, indent=2)
    
    # Output for Claude Code
    print(json.dumps({
        "continue": True,
        "session_id": session_id,
        "trace_id": trace_id,
        "gsd_event_id": event.event_id,
    }))


if __name__ == "__main__":
    main()
