#!/usr/bin/env python3
"""
Subagent Stop Hook

Author: David Sienkowski
GitHub: https://github.com/davesienkowski

Runs when a subagent (spawned Claude instance) completes execution.
Critical for tracking GSD's orchestrator → agent delegation pattern.

This captures when specialist agents like gsd-researcher, gsd-planner,
gsd-executor, gsd-plan-checker, etc. complete their work.
"""

import json
import sys
import os
import re

# Add hooks directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gsd_logger import get_logger, EventType


# Known GSD agent types and their purposes
GSD_AGENTS = {
    "gsd-researcher": "Domain research and discovery",
    "gsd-phase-researcher": "Phase-specific research",
    "gsd-planner": "Plan generation",
    "gsd-plan-checker": "Plan verification",
    "gsd-executor": "Task execution",
    "gsd-verifier": "Output verification",
    "gsd-reviewer": "Code review",
    "gsd-documenter": "Documentation generation",
}


def identify_gsd_agent(agent_name: str) -> dict | None:
    """
    Identify if this is a GSD agent and extract metadata.
    
    Returns agent info dict or None if not a GSD agent.
    """
    if not agent_name:
        return None
    
    agent_lower = agent_name.lower()
    
    # Direct match
    if agent_lower in GSD_AGENTS:
        return {
            "agent_type": agent_lower,
            "purpose": GSD_AGENTS[agent_lower],
            "is_gsd_agent": True
        }
    
    # Partial match (e.g., "gsd-researcher-auth" matches "gsd-researcher")
    for known_agent, purpose in GSD_AGENTS.items():
        if agent_lower.startswith(known_agent):
            return {
                "agent_type": known_agent,
                "agent_variant": agent_lower,
                "purpose": purpose,
                "is_gsd_agent": True
            }
    
    # Check for gsd- prefix (custom/unknown agent)
    if agent_lower.startswith("gsd-"):
        return {
            "agent_type": agent_lower,
            "purpose": "Custom GSD agent",
            "is_gsd_agent": True
        }
    
    return None


def extract_agent_results(output_summary: str) -> dict:
    """
    Extract meaningful results from agent output summary.
    """
    results = {
        "has_output": bool(output_summary),
        "output_length": len(output_summary) if output_summary else 0,
    }
    
    if not output_summary:
        return results
    
    # Count findings/items
    finding_patterns = [
        (r'found\s+(\d+)', "findings_count"),
        (r'(\d+)\s+task', "tasks_mentioned"),
        (r'(\d+)\s+issue', "issues_found"),
        (r'(\d+)\s+error', "errors_found"),
        (r'(\d+)\s+file', "files_affected"),
    ]
    
    for pattern, key in finding_patterns:
        match = re.search(pattern, output_summary, re.IGNORECASE)
        if match:
            results[key] = int(match.group(1))
    
    # Detect success/failure indicators
    if any(ind in output_summary.lower() for ind in ["success", "complete", "done", "✓", "✅"]):
        results["outcome_indicator"] = "success"
    elif any(ind in output_summary.lower() for ind in ["fail", "error", "✗", "❌"]):
        results["outcome_indicator"] = "failure"
    
    # Check for plan-related output
    if "PLAN.md" in output_summary or "plan" in output_summary.lower():
        results["plan_related"] = True
        task_count = len(re.findall(r'<task', output_summary))
        if task_count > 0:
            results["plan_task_count"] = task_count
    
    # Check for research-related output
    if any(w in output_summary.lower() for w in ["research", "found", "discovered", "learned"]):
        results["research_related"] = True
    
    # Check for verification-related output
    if any(w in output_summary.lower() for w in ["verify", "check", "valid", "pass", "fail"]):
        results["verification_related"] = True
    
    return results


def main():
    """Main hook execution."""
    try:
        # Read hook input from stdin
        input_data = sys.stdin.read()
        if not input_data.strip():
            print(json.dumps({"continue": True}))
            return
        
        hook_input = json.loads(input_data)
    except json.JSONDecodeError as e:
        sys.stderr.write(f"[GSD Hook] JSON decode error: {e}\n")
        print(json.dumps({"continue": True}))
        return
    
    # Extract subagent information
    agent_name = hook_input.get("agent_name", "unknown")
    exit_reason = hook_input.get("exit_reason", "completed")
    output_summary = hook_input.get("output_summary", "")
    tokens_used = hook_input.get("tokens_used", 0)
    duration_ms = hook_input.get("duration_ms", 0)
    session_id = hook_input.get("session_id")
    
    # Set session ID if provided
    if session_id:
        os.environ["GSD_SESSION_ID"] = session_id
    
    # Initialize logger
    logger = get_logger()
    
    # Identify if this is a GSD agent
    gsd_info = identify_gsd_agent(agent_name)
    
    # Extract results from output
    results = extract_agent_results(output_summary)
    
    # Build payload
    payload = {
        "agent": agent_name,
        "exit_reason": exit_reason,
        "tokens_used": tokens_used,
        "duration_ms": duration_ms,
        "output_summary_length": len(output_summary) if output_summary else 0,
        **results
    }
    
    if gsd_info:
        payload["gsd_agent_type"] = gsd_info.get("agent_type")
        payload["gsd_agent_purpose"] = gsd_info.get("purpose")
        payload["is_gsd_agent"] = True
    else:
        payload["is_gsd_agent"] = False
    
    # Determine event type based on exit reason
    if exit_reason in ("completed", "success", "done"):
        event_type = EventType.AGENT_COMPLETED
    elif exit_reason in ("error", "failed", "exception"):
        event_type = EventType.AGENT_ERROR
        payload["error"] = output_summary[:500] if output_summary else "Unknown error"
    elif exit_reason in ("timeout", "cancelled"):
        event_type = EventType.AGENT_TIMEOUT
    else:
        event_type = EventType.AGENT_COMPLETED
    
    # Log the event
    event = logger.log(event_type, payload, duration_ms=duration_ms)
    
    # If this was a GSD agent, also log specific events based on agent type
    if gsd_info:
        agent_type = gsd_info.get("agent_type", "")
        
        # Plan checker completed - log verification result
        if "checker" in agent_type and results.get("verification_related"):
            passed = results.get("outcome_indicator") == "success"
            logger.log_plan_verified(
                passed=passed,
                issues=[] if passed else [output_summary[:200]]
            )
        
        # Researcher completed - log research completion
        if "researcher" in agent_type:
            logger.log(EventType.RESEARCH_COMPLETED, {
                "agent": agent_name,
                "findings_count": results.get("findings_count", 0),
                "duration_ms": duration_ms
            })
        
        # Planner completed - might have generated a plan
        if "planner" in agent_type and results.get("plan_related"):
            logger.log_plan_generated(
                plan_file="PLAN.md",
                task_count=results.get("plan_task_count", 0),
                summary=output_summary[:500] if output_summary else None
            )
    
    # Pop from parent stack (matching push in pre_tool_use)
    logger.pop_parent()
    
    # Always continue
    print(json.dumps({
        "continue": True,
        "gsd_event_id": event.event_id,
        "gsd_agent_info": gsd_info
    }))


if __name__ == "__main__":
    main()
