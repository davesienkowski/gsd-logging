#!/usr/bin/env python3
"""
Post-Tool Use Hook

Author: David Sienkowski
GitHub: https://github.com/davesienkowski

Runs after each tool execution in Claude Code.
Captures tool results and detects GSD workflow events from output.

Claude Code passes hook context via stdin as JSON.
"""

import json
import sys
import os
import re

# Add hooks directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gsd_logger import get_logger, EventType


def parse_gsd_log_blocks(output: str) -> list[dict]:
    """
    Parse structured <gsd_log> blocks from output.
    
    GSD agents can emit structured logs like:
    <gsd_log>{"event": "task_completed", "task_id": "001", ...}</gsd_log>
    """
    blocks = []
    pattern = r'<gsd_log>(.*?)</gsd_log>'
    
    for match in re.finditer(pattern, output, re.DOTALL):
        try:
            data = json.loads(match.group(1).strip())
            blocks.append(data)
        except json.JSONDecodeError:
            pass
    
    return blocks


def detect_plan_generation(output: str) -> dict | None:
    """Detect plan generation from output."""
    if "PLAN.md" not in output:
        return None
    
    # Check for creation indicators
    if any(ind in output.lower() for ind in ["created", "generated", "wrote", "written"]):
        # Count tasks
        task_count = len(re.findall(r'<task\s+type=', output))
        if task_count == 0:
            # Try alternate patterns
            task_count = len(re.findall(r'##\s+Task\s+\d+', output))
        
        return {
            "detected": True,
            "task_count": task_count,
            "summary": output[:500]
        }
    
    return None


def detect_phase_events(output: str) -> dict | None:
    """Detect phase start/completion from output."""
    # Phase start patterns
    start_patterns = [
        r'Phase\s+(\d+(?:\.\d+)?)[:\s]+(\w+)',
        r'Starting\s+phase\s+(\d+(?:\.\d+)?)',
        r'Executing\s+phase\s+(\d+(?:\.\d+)?)',
    ]
    
    for pattern in start_patterns:
        match = re.search(pattern, output, re.IGNORECASE)
        if match:
            return {
                "type": "phase_started",
                "phase_number": match.group(1),
                "phase_name": match.group(2) if len(match.groups()) > 1 else None
            }
    
    # Phase completion patterns
    complete_patterns = [
        r'Phase\s+(\d+(?:\.\d+)?)\s+complete',
        r'Completed\s+phase\s+(\d+(?:\.\d+)?)',
        r'✅\s*Phase\s+(\d+(?:\.\d+)?)',
    ]
    
    for pattern in complete_patterns:
        match = re.search(pattern, output, re.IGNORECASE)
        if match:
            return {
                "type": "phase_completed",
                "phase_number": match.group(1)
            }
    
    return None


def detect_verification_result(output: str) -> dict | None:
    """Detect task verification results from output."""
    # Success patterns
    success_patterns = [
        r'✓',
        r'✅',
        r'\[PASS(ED)?\]',
        r'verification\s+(passed|succeeded|successful)',
        r'test(s)?\s+passed',
    ]
    
    for pattern in success_patterns:
        if re.search(pattern, output, re.IGNORECASE):
            return {
                "result": "passed",
                "output_snippet": output[:200]
            }
    
    # Failure patterns
    failure_patterns = [
        r'✗',
        r'❌',
        r'\[FAIL(ED)?\]',
        r'verification\s+failed',
        r'test(s)?\s+failed',
        r'error:',
    ]
    
    for pattern in failure_patterns:
        if re.search(pattern, output, re.IGNORECASE):
            return {
                "result": "failed",
                "output_snippet": output[:200]
            }
    
    return None


def detect_milestone_events(output: str) -> dict | None:
    """Detect milestone events from output."""
    if "milestone" not in output.lower():
        return None
    
    # Milestone completion
    if re.search(r'milestone\s+(complete|finished|done)', output, re.IGNORECASE):
        version_match = re.search(r'v?(\d+\.\d+\.\d+)', output)
        return {
            "type": "milestone_completed",
            "version": version_match.group(1) if version_match else None
        }
    
    # Milestone start
    if re.search(r'(starting|beginning|new)\s+milestone', output, re.IGNORECASE):
        return {"type": "milestone_started"}
    
    return None


def detect_errors(output: str, exit_code: int) -> dict | None:
    """Detect errors from output and exit code."""
    if exit_code == 0:
        # Check for error patterns even with 0 exit code
        error_patterns = [
            r'error:\s*(.{1,100})',
            r'exception:\s*(.{1,100})',
            r'failed:\s*(.{1,100})',
            r'traceback',
        ]
        
        for pattern in error_patterns:
            match = re.search(pattern, output, re.IGNORECASE)
            if match:
                return {
                    "error_type": "soft_error",
                    "message": match.group(1) if match.lastindex else "Unknown error",
                    "exit_code": exit_code
                }
        return None
    
    # Non-zero exit code
    error_msg = "Unknown error"
    
    # Try to extract error message
    patterns = [
        r'error:\s*(.{1,200})',
        r'Error:\s*(.{1,200})',
        r'failed:\s*(.{1,200})',
        r'^(.{1,200})$',  # First line as fallback
    ]
    
    for pattern in patterns:
        match = re.search(pattern, output, re.MULTILINE)
        if match:
            error_msg = match.group(1).strip()
            break
    
    return {
        "error_type": "tool_failure",
        "message": error_msg,
        "exit_code": exit_code
    }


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
    
    # Extract tool information
    tool_name = hook_input.get("tool_name", "unknown")
    tool_output = str(hook_input.get("tool_output", ""))
    exit_code = hook_input.get("exit_code", 0)
    duration_ms = hook_input.get("duration_ms", 0)
    session_id = hook_input.get("session_id")
    
    # Set session ID if provided
    if session_id:
        os.environ["GSD_SESSION_ID"] = session_id
    
    # Initialize logger
    logger = get_logger()
    
    # Log basic tool completion
    logger.log_tool_post(
        tool_name=tool_name,
        exit_code=exit_code,
        duration_ms=duration_ms,
        output_length=len(tool_output)
    )
    
    # Parse any structured GSD log blocks
    gsd_blocks = parse_gsd_log_blocks(tool_output)
    for block in gsd_blocks:
        event_name = block.pop("event", "unknown")
        
        # Map common event names to EventType
        event_mapping = {
            "task_completed": EventType.TASK_COMPLETED,
            "task_started": EventType.TASK_STARTED,
            "task_failed": EventType.TASK_FAILED,
            "plan_generated": EventType.PLAN_GENERATED,
            "plan_verified": EventType.PLAN_VERIFIED,
            "phase_started": EventType.PHASE_STARTED,
            "phase_completed": EventType.PHASE_COMPLETED,
            "error": EventType.ERROR_OCCURRED,
        }
        
        event_type = event_mapping.get(event_name)
        if event_type:
            logger.log(event_type, block)
    
    # Detect plan generation
    plan_info = detect_plan_generation(tool_output)
    if plan_info and plan_info.get("detected"):
        logger.log_plan_generated(
            plan_file="PLAN.md",
            task_count=plan_info["task_count"],
            summary=plan_info["summary"]
        )
    
    # Detect phase events
    phase_info = detect_phase_events(tool_output)
    if phase_info:
        if phase_info["type"] == "phase_started":
            logger.log_phase_start(
                phase_number=phase_info["phase_number"],
                phase_name=phase_info.get("phase_name", "")
            )
        elif phase_info["type"] == "phase_completed":
            logger.log(EventType.PHASE_COMPLETED, {
                "phase_number": phase_info["phase_number"]
            })
    
    # Detect verification results
    verification = detect_verification_result(tool_output)
    if verification:
        logger.log(EventType.TASK_VERIFICATION, verification)
    
    # Detect milestone events
    milestone_info = detect_milestone_events(tool_output)
    if milestone_info:
        if milestone_info["type"] == "milestone_completed":
            logger.log(EventType.MILESTONE_COMPLETED, {
                "version": milestone_info.get("version")
            })
        elif milestone_info["type"] == "milestone_started":
            logger.log(EventType.MILESTONE_STARTED, {})
    
    # Detect errors
    error_info = detect_errors(tool_output, exit_code)
    if error_info:
        logger.log_error(
            error_type=error_info["error_type"],
            message=error_info["message"],
            recoverable=exit_code == 0,  # Soft errors are recoverable
            details={"exit_code": error_info["exit_code"]}
        )
    
    # Always continue
    print(json.dumps({"continue": True}))


if __name__ == "__main__":
    main()
