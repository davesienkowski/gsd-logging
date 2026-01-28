#!/usr/bin/env python3
"""
Session End Hook

Author: David Sienkowski
GitHub: https://github.com/davesienkowski

Runs when a Claude Code session ends.
Calculates session statistics and finalizes logging.
"""

import json
import sys
import os
from pathlib import Path
from datetime import datetime, timezone
from collections import defaultdict

# Add hooks directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gsd_logger import get_logger


def calculate_session_stats(session_id: str) -> dict:
    """
    Calculate comprehensive statistics from session log.
    
    Reads the session's JSONL file and aggregates metrics.
    """
    session_file = Path(f".gsd/logs/sessions/{session_id}.jsonl")
    
    stats = {
        # Counts
        "total_events": 0,
        "commands_invoked": 0,
        "commands_completed": 0,
        "commands_failed": 0,
        "tasks_started": 0,
        "tasks_completed": 0,
        "tasks_failed": 0,
        "tasks_verification_passed": 0,
        "tasks_verification_failed": 0,
        "agents_spawned": 0,
        "agents_completed": 0,
        "agents_errored": 0,
        "plans_generated": 0,
        "plans_verified": 0,
        "plans_revision_requested": 0,
        "phases_started": 0,
        "phases_completed": 0,
        "errors_occurred": 0,
        "errors_recovered": 0,
        "context_warnings": 0,
        
        # Aggregates
        "total_duration_ms": 0,
        "total_tokens_used": 0,
        "tool_calls": 0,
        
        # Breakdowns
        "commands_by_type": defaultdict(int),
        "agents_by_type": defaultdict(int),
        "errors_by_type": defaultdict(int),
        "event_types": defaultdict(int),
        
        # Derived metrics
        "task_success_rate": 0.0,
        "command_success_rate": 0.0,
        "agent_success_rate": 0.0,
    }
    
    if not session_file.exists():
        return stats
    
    events = []
    try:
        with open(session_file) as f:
            for line in f:
                if line.strip():
                    events.append(json.loads(line))
    except (json.JSONDecodeError, OSError) as e:
        stats["parse_error"] = str(e)
        return stats
    
    stats["total_events"] = len(events)
    
    for event in events:
        event_type = event.get("event_type", "")
        payload = event.get("payload", {})
        
        # Count by event type
        stats["event_types"][event_type] += 1
        
        # Aggregate durations
        if "duration_ms" in event:
            stats["total_duration_ms"] += event["duration_ms"]
        if "duration_ms" in payload:
            stats["total_duration_ms"] += payload["duration_ms"]
        
        # Aggregate tokens
        if "tokens_used" in payload:
            stats["total_tokens_used"] += payload["tokens_used"]
        
        # Command events
        if event_type == "gsd.command.invoked":
            stats["commands_invoked"] += 1
            cmd = payload.get("command", "unknown")
            stats["commands_by_type"][cmd] += 1
        elif event_type == "gsd.command.completed":
            stats["commands_completed"] += 1
        elif event_type == "gsd.command.failed":
            stats["commands_failed"] += 1
        
        # Task events
        elif event_type == "gsd.task.started":
            stats["tasks_started"] += 1
        elif event_type == "gsd.task.completed":
            stats["tasks_completed"] += 1
            if payload.get("verification_passed"):
                stats["tasks_verification_passed"] += 1
            else:
                stats["tasks_verification_failed"] += 1
        elif event_type == "gsd.task.failed":
            stats["tasks_failed"] += 1
        
        # Agent events
        elif event_type == "gsd.agent.spawned":
            stats["agents_spawned"] += 1
            agent = payload.get("agent", "unknown")
            stats["agents_by_type"][agent] += 1
        elif event_type == "gsd.agent.completed":
            stats["agents_completed"] += 1
        elif event_type == "gsd.agent.error":
            stats["agents_errored"] += 1
        
        # Plan events
        elif event_type == "gsd.plan.generated":
            stats["plans_generated"] += 1
        elif event_type == "gsd.plan.verified":
            stats["plans_verified"] += 1
        elif event_type == "gsd.plan.revision_requested":
            stats["plans_revision_requested"] += 1
        
        # Phase events
        elif event_type == "gsd.phase.started":
            stats["phases_started"] += 1
        elif event_type == "gsd.phase.completed":
            stats["phases_completed"] += 1
        
        # Error events
        elif event_type == "gsd.error.occurred":
            stats["errors_occurred"] += 1
            err_type = payload.get("error_type", "unknown")
            stats["errors_by_type"][err_type] += 1
        elif event_type == "gsd.error.recovered":
            stats["errors_recovered"] += 1
        
        # Context events
        elif event_type == "gsd.context.warning":
            stats["context_warnings"] += 1
        
        # Tool events
        elif event_type in ("gsd.tool.pre_use", "gsd.tool.post_use"):
            if event_type == "gsd.tool.pre_use":
                stats["tool_calls"] += 1
    
    # Calculate derived metrics
    total_tasks = stats["tasks_completed"] + stats["tasks_failed"]
    if total_tasks > 0:
        stats["task_success_rate"] = stats["tasks_verification_passed"] / total_tasks
    
    total_commands = stats["commands_completed"] + stats["commands_failed"]
    if total_commands > 0:
        stats["command_success_rate"] = stats["commands_completed"] / total_commands
    
    total_agents = stats["agents_completed"] + stats["agents_errored"]
    if total_agents > 0:
        stats["agent_success_rate"] = stats["agents_completed"] / total_agents
    
    # Convert defaultdicts to regular dicts for JSON serialization
    stats["commands_by_type"] = dict(stats["commands_by_type"])
    stats["agents_by_type"] = dict(stats["agents_by_type"])
    stats["errors_by_type"] = dict(stats["errors_by_type"])
    stats["event_types"] = dict(stats["event_types"])
    
    return stats


def calculate_session_duration() -> int | None:
    """Calculate session duration in milliseconds."""
    start_time = os.environ.get("GSD_SESSION_START")
    if not start_time:
        return None
    
    try:
        start = datetime.fromisoformat(start_time.replace('Z', '+00:00'))
        end = datetime.now(timezone.utc)
        delta = end - start
        return int(delta.total_seconds() * 1000)
    except (ValueError, TypeError):
        return None


def main():
    """Main hook execution."""
    try:
        # Read hook input from stdin
        input_data = sys.stdin.read()
        hook_input = json.loads(input_data) if input_data.strip() else {}
    except json.JSONDecodeError:
        hook_input = {}
    
    session_id = os.environ.get("GSD_SESSION_ID", "unknown")
    
    # Initialize logger
    logger = get_logger()
    
    # Calculate session statistics
    stats = calculate_session_stats(session_id)
    
    # Add timing info
    session_duration = calculate_session_duration()
    if session_duration:
        stats["session_duration_ms"] = session_duration
    
    stats["ended_at"] = datetime.now(timezone.utc).isoformat()
    
    # Log session end
    event = logger.log_session_end(stats)
    
    # Update session metadata file
    metadata_file = Path(f".gsd/logs/sessions/{session_id}.meta.json")
    if metadata_file.exists():
        try:
            with open(metadata_file) as f:
                metadata = json.load(f)
            
            metadata["ended_at"] = stats["ended_at"]
            metadata["duration_ms"] = session_duration
            metadata["stats"] = {
                "total_events": stats["total_events"],
                "commands_invoked": stats["commands_invoked"],
                "tasks_completed": stats["tasks_completed"],
                "task_success_rate": stats["task_success_rate"],
                "errors_occurred": stats["errors_occurred"],
            }
            
            with open(metadata_file, 'w') as f:
                json.dump(metadata, f, indent=2)
        except (json.JSONDecodeError, OSError):
            pass
    
    # Print summary to stderr for visibility
    print(f"""
╔══════════════════════════════════════════════════════════════╗
║                    GSD Session Summary                       ║
╠══════════════════════════════════════════════════════════════╣
║  Session ID: {session_id:<46} ║
║  Duration:   {f"{session_duration/1000:.1f}s" if session_duration else "N/A":<46} ║
║  Events:     {stats['total_events']:<46} ║
║  Commands:   {stats['commands_invoked']:<46} ║
║  Tasks:      {stats['tasks_completed']}/{stats['tasks_started']} completed{" ":<34} ║
║  Success:    {f"{stats['task_success_rate']*100:.1f}%" if stats['task_success_rate'] else "N/A":<46} ║
║  Errors:     {stats['errors_occurred']:<46} ║
╚══════════════════════════════════════════════════════════════╝
""", file=sys.stderr)
    
    # Output for Claude Code
    print(json.dumps({
        "continue": True,
        "session_id": session_id,
        "gsd_event_id": event.event_id,
        "stats_summary": {
            "total_events": stats["total_events"],
            "task_success_rate": stats["task_success_rate"],
            "errors": stats["errors_occurred"],
        }
    }))


if __name__ == "__main__":
    main()
