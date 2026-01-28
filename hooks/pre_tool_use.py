#!/usr/bin/env python3
"""
Pre-Tool Use Hook

Author: David Sienkowski
GitHub: https://github.com/davesienkowski

Runs before each tool execution in Claude Code.
Captures tool invocation and detects GSD-specific patterns.

Claude Code passes hook context via stdin as JSON.
"""

import json
import sys
import os
import re

# Add hooks directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gsd_logger import get_logger, EventType


def detect_gsd_command(tool_name: str, tool_input: dict) -> str | None:
    """
    Detect if this tool use is invoking a GSD command.
    
    Returns the command name if detected, None otherwise.
    """
    if tool_name != "Bash":
        return None
    
    command = tool_input.get("command", "") or tool_input.get("bash_command", "")
    
    # Check for /gsd: command patterns
    gsd_match = re.search(r'/gsd:[\w-]+', command)
    if gsd_match:
        return gsd_match.group(0)
    
    # Check for gsd- agent invocations
    agent_match = re.search(r'gsd-[\w-]+', command)
    if agent_match:
        return agent_match.group(0)
    
    return None


def detect_gsd_patterns(tool_name: str, tool_input: dict) -> dict:
    """
    Detect various GSD-related patterns in tool input.
    
    Returns metadata about detected patterns.
    """
    patterns = {
        "is_gsd_related": False,
        "gsd_command": None,
        "gsd_agent": None,
        "gsd_file": None,
        "planning_related": False,
    }
    
    # Check for GSD command
    gsd_cmd = detect_gsd_command(tool_name, tool_input)
    if gsd_cmd:
        patterns["is_gsd_related"] = True
        if gsd_cmd.startswith("/gsd:"):
            patterns["gsd_command"] = gsd_cmd
        else:
            patterns["gsd_agent"] = gsd_cmd
    
    # Check for GSD file operations
    if tool_name in ("Read", "Write", "Edit"):
        path = tool_input.get("path", "") or tool_input.get("file_path", "")
        if ".gsd/" in path or ".planning/" in path:
            patterns["is_gsd_related"] = True
            patterns["gsd_file"] = path
        if "PLAN.md" in path or "ROADMAP.md" in path or "REQUIREMENTS.md" in path:
            patterns["is_gsd_related"] = True
            patterns["planning_related"] = True
            patterns["gsd_file"] = path
    
    # Check bash commands for GSD patterns
    if tool_name == "Bash":
        command = tool_input.get("command", "") or tool_input.get("bash_command", "")
        if any(p in command for p in [".gsd/", ".planning/", "PLAN.md", "ROADMAP.md"]):
            patterns["is_gsd_related"] = True
            patterns["planning_related"] = True
    
    return patterns


def main():
    """Main hook execution."""
    try:
        # Read hook input from stdin
        input_data = sys.stdin.read()
        if not input_data.strip():
            # No input, just continue
            print(json.dumps({"continue": True}))
            return
        
        hook_input = json.loads(input_data)
    except json.JSONDecodeError as e:
        # Malformed input, log and continue
        sys.stderr.write(f"[GSD Hook] JSON decode error: {e}\n")
        print(json.dumps({"continue": True}))
        return
    
    # Extract tool information
    tool_name = hook_input.get("tool_name", "unknown")
    tool_input = hook_input.get("tool_input", {})
    session_id = hook_input.get("session_id")
    
    # Set session ID if provided
    if session_id:
        os.environ["GSD_SESSION_ID"] = session_id
    
    # Initialize logger
    logger = get_logger()
    
    # Detect GSD patterns
    patterns = detect_gsd_patterns(tool_name, tool_input)
    
    # Log the pre-tool event
    event = logger.log_tool_pre(
        tool_name=tool_name,
        tool_input=tool_input,
        gsd_command=patterns.get("gsd_command")
    )
    
    # If this is a GSD command invocation, log command start
    if patterns.get("gsd_command"):
        logger.log_command_start(
            patterns["gsd_command"],
            args={"tool_input": tool_input}
        )
    
    # If spawning a GSD agent, log agent spawn
    if patterns.get("gsd_agent"):
        # Try to extract task from command
        command = tool_input.get("command", "")
        task_match = re.search(r'"([^"]+)"', command)
        task = task_match.group(1) if task_match else "Unknown task"
        
        logger.log_agent_spawn(
            agent_name=patterns["gsd_agent"],
            task=task
        )
    
    # Always continue (don't block tool execution)
    print(json.dumps({
        "continue": True,
        "gsd_event_id": event.event_id,
        "gsd_patterns": patterns
    }))


if __name__ == "__main__":
    main()
