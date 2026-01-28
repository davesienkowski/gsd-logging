# GSD Logging & Observability Implementation Guide

**Author:** David Sienkowski - https://github.com/davesienkowski

## Building Traceability into Meta-Prompting Frameworks

---

## Executive Summary

To benchmark GSD effectively, you first need to **observe what it's doing**. This guide shows you how to implement comprehensive logging that captures every step, decision, error, and state transition in GSD's workflow.

**The good news:** Claude Code has native OpenTelemetry support and a powerful hooks system. You don't need to build from scratch—you need to extend what exists with GSD-specific semantics.

**The architecture:**
```
┌─────────────────────────────────────────────────────────────────┐
│                        GSD Command                              │
│                    (e.g., /gsd:plan-phase)                      │
└───────────────────────────┬─────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────────┐
│                  Claude Code Hooks Layer                        │
│  PreToolUse │ PostToolUse │ SubagentStop │ Stop │ etc.          │
└───────────────────────────┬─────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────────┐
│                   GSD Event Enrichment                          │
│  + gsd_command │ + workflow_id │ + phase │ + agent_type         │
└───────────────────────────┬─────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────────────┐
│                     Event Storage                               │
│        Local Files │ SQLite │ OpenTelemetry Backend             │
└─────────────────────────────────────────────────────────────────┘
```

---

## Part 1: Understanding What to Log

### GSD-Specific Events (Beyond Claude Code Native Events)

Claude Code's native telemetry tracks tool calls and API requests. But GSD has higher-level concepts that need tracking:

| GSD Concept | What to Capture | Why It Matters |
|-------------|-----------------|----------------|
| **Command Invocation** | Which `/gsd:*` command, parameters, timestamp | Entry point for all workflows |
| **Workflow Transitions** | new-project → research → requirements → roadmap | Verify correct sequencing |
| **Agent Spawning** | Which specialist agent, parent context | Track orchestrator → agent delegation |
| **Plan Generation** | PLAN.md content, task count, verification criteria | Planning quality metrics |
| **Plan Verification** | Checker results, revision requests, final approval | Verify the verify loop works |
| **Task Execution** | Task ID, status, verification result | Track completion and failures |
| **Phase Transitions** | Phase start/end, success criteria met | Multi-phase coherence |
| **Context Management** | Files loaded, context size, compaction events | Context rot detection |
| **Errors & Recovery** | Error type, recovery action, success | Robustness metrics |

### Event Schema Design

Every GSD event should follow this structure:

```json
{
  "timestamp": "2025-01-27T14:32:01.123Z",
  "event_type": "gsd.plan.task_completed",
  "session_id": "sess_abc123",
  "workflow_id": "wf_xyz789",
  
  "gsd_context": {
    "command": "/gsd:execute-phase",
    "project": "todo-api",
    "milestone": "1.0.0",
    "phase": "2-api-endpoints",
    "agent": "gsd-executor"
  },
  
  "payload": {
    "task_id": "task_003",
    "task_name": "Create login endpoint with JWT",
    "status": "completed",
    "verification_passed": true,
    "verification_output": "curl returns 200 + Set-Cookie",
    "duration_ms": 45230,
    "tokens_used": 12450
  },
  
  "parent_event_id": "evt_parent456",
  "trace_id": "trace_full_session"
}
```

---

## Part 2: Leveraging Claude Code's Native Infrastructure

### Option A: Claude Code Hooks (Recommended Starting Point)

Claude Code provides lifecycle hooks that GSD can tap into. Configure in `.claude/settings.json`:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "",
        "hooks": [
          {
            "type": "command",
            "command": "python .gsd/hooks/pre_tool_use.py"
          }
        ]
      }
    ],
    "PostToolUse": [
      {
        "matcher": "",
        "hooks": [
          {
            "type": "command",
            "command": "python .gsd/hooks/post_tool_use.py"
          }
        ]
      }
    ],
    "SubagentStop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python .gsd/hooks/subagent_stop.py"
          }
        ]
      }
    ],
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python .gsd/hooks/session_stop.py"
          }
        ]
      }
    ],
    "SessionStart": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python .gsd/hooks/session_start.py"
          }
        ]
      }
    ],
    "SessionEnd": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python .gsd/hooks/session_end.py"
          }
        ]
      }
    ]
  }
}
```

### Option B: OpenTelemetry Native Export

Claude Code has built-in OTEL support. Enable it with environment variables:

```bash
# Enable telemetry
export CLAUDE_CODE_ENABLE_TELEMETRY=1

# Configure exporters
export OTEL_METRICS_EXPORTER=otlp
export OTEL_LOGS_EXPORTER=otlp

# OTLP endpoint (choose your backend)
export OTEL_EXPORTER_OTLP_PROTOCOL=grpc
export OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317

# For Grafana Cloud
# export OTEL_EXPORTER_OTLP_ENDPOINT="https://otlp-gateway-prod-us-central-0.grafana.net/otlp"
# export OTEL_EXPORTER_OTLP_HEADERS="Authorization=Basic <base64-encoded-credentials>"

# Faster export for debugging (default: 60s metrics, 5s logs)
export OTEL_METRIC_EXPORT_INTERVAL=10000
export OTEL_LOGS_EXPORT_INTERVAL=5000
```

**Native events Claude Code emits:**
- `claude_code.tool_result` - Tool execution completion
- `claude_code.api_request` - API calls to Claude
- `claude_code.api_error` - API failures
- `claude_code.tool_decision` - Permission decisions (accept/reject)

---

## Part 3: GSD-Specific Logging Implementation

### Directory Structure

```
.gsd/
├── hooks/
│   ├── pre_tool_use.py
│   ├── post_tool_use.py
│   ├── subagent_stop.py
│   ├── session_start.py
│   ├── session_end.py
│   └── gsd_logger.py          # Shared logging utilities
├── logs/
│   ├── events.jsonl           # All events (append-only)
│   ├── sessions/              # Per-session logs
│   │   └── sess_abc123.jsonl
│   └── workflows/             # Per-workflow traces
│       └── wf_xyz789.jsonl
├── state/
│   └── current_context.json   # Current GSD state for enrichment
└── config/
    └── logging_config.yaml    # Logging configuration
```

### Core Logger Module

```python
# .gsd/hooks/gsd_logger.py
"""
GSD Logging Module

Provides structured logging for GSD workflows with context enrichment.
"""

import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from dataclasses import dataclass, asdict
from enum import Enum

class EventType(Enum):
    # Session events
    SESSION_START = "gsd.session.start"
    SESSION_END = "gsd.session.end"
    
    # Command events
    COMMAND_INVOKED = "gsd.command.invoked"
    COMMAND_COMPLETED = "gsd.command.completed"
    COMMAND_FAILED = "gsd.command.failed"
    
    # Workflow events
    WORKFLOW_START = "gsd.workflow.start"
    WORKFLOW_TRANSITION = "gsd.workflow.transition"
    WORKFLOW_COMPLETE = "gsd.workflow.complete"
    
    # Agent events
    AGENT_SPAWNED = "gsd.agent.spawned"
    AGENT_COMPLETED = "gsd.agent.completed"
    AGENT_ERROR = "gsd.agent.error"
    
    # Planning events
    PLAN_GENERATED = "gsd.plan.generated"
    PLAN_VERIFIED = "gsd.plan.verified"
    PLAN_REVISION_REQUESTED = "gsd.plan.revision_requested"
    
    # Task events
    TASK_STARTED = "gsd.task.started"
    TASK_COMPLETED = "gsd.task.completed"
    TASK_FAILED = "gsd.task.failed"
    TASK_VERIFICATION = "gsd.task.verification"
    
    # Phase events
    PHASE_STARTED = "gsd.phase.started"
    PHASE_COMPLETED = "gsd.phase.completed"
    
    # Milestone events
    MILESTONE_STARTED = "gsd.milestone.started"
    MILESTONE_COMPLETED = "gsd.milestone.completed"
    
    # Context events
    CONTEXT_LOADED = "gsd.context.loaded"
    CONTEXT_COMPACTED = "gsd.context.compacted"
    CONTEXT_WARNING = "gsd.context.warning"
    
    # Tool events (enriched from Claude Code)
    TOOL_PRE_USE = "gsd.tool.pre_use"
    TOOL_POST_USE = "gsd.tool.post_use"
    
    # Error events
    ERROR_OCCURRED = "gsd.error.occurred"
    ERROR_RECOVERED = "gsd.error.recovered"


@dataclass
class GSDContext:
    """Current GSD execution context for event enrichment."""
    command: Optional[str] = None
    project: Optional[str] = None
    milestone: Optional[str] = None
    phase: Optional[str] = None
    agent: Optional[str] = None
    workflow_id: Optional[str] = None
    
    @classmethod
    def load(cls) -> "GSDContext":
        """Load current context from state file."""
        state_file = Path(".gsd/state/current_context.json")
        if state_file.exists():
            with open(state_file) as f:
                data = json.load(f)
                return cls(**data)
        return cls()
    
    def save(self):
        """Persist current context to state file."""
        state_file = Path(".gsd/state/current_context.json")
        state_file.parent.mkdir(parents=True, exist_ok=True)
        with open(state_file, 'w') as f:
            json.dump(asdict(self), f, indent=2)


@dataclass
class GSDEvent:
    """Structured GSD event."""
    event_type: str
    payload: dict
    timestamp: str = None
    event_id: str = None
    session_id: str = None
    workflow_id: str = None
    gsd_context: dict = None
    parent_event_id: str = None
    trace_id: str = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now(timezone.utc).isoformat()
        if self.event_id is None:
            self.event_id = f"evt_{uuid.uuid4().hex[:12]}"
        if self.session_id is None:
            self.session_id = os.environ.get("GSD_SESSION_ID", f"sess_{uuid.uuid4().hex[:8]}")
    
    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp,
            "event_id": self.event_id,
            "event_type": self.event_type,
            "session_id": self.session_id,
            "workflow_id": self.workflow_id,
            "gsd_context": self.gsd_context,
            "payload": self.payload,
            "parent_event_id": self.parent_event_id,
            "trace_id": self.trace_id
        }
    
    def to_json(self) -> str:
        return json.dumps(self.to_dict())


class GSDLogger:
    """
    Central logging facility for GSD.
    
    Writes to multiple destinations:
    - Local JSONL files (always)
    - OpenTelemetry (if configured)
    - External services (if configured)
    """
    
    def __init__(self, log_dir: Path = None):
        self.log_dir = log_dir or Path(".gsd/logs")
        self.log_dir.mkdir(parents=True, exist_ok=True)
        
        self.events_file = self.log_dir / "events.jsonl"
        self.session_id = os.environ.get("GSD_SESSION_ID", f"sess_{uuid.uuid4().hex[:8]}")
        self.trace_id = os.environ.get("GSD_TRACE_ID", f"trace_{uuid.uuid4().hex[:16]}")
        
        # Load current context
        self.context = GSDContext.load()
        
        # Stack for tracking parent events
        self._event_stack: list[str] = []
    
    def log(
        self,
        event_type: EventType,
        payload: dict,
        parent_event_id: str = None
    ) -> GSDEvent:
        """Log a GSD event."""
        
        # Auto-detect parent from stack if not provided
        if parent_event_id is None and self._event_stack:
            parent_event_id = self._event_stack[-1]
        
        event = GSDEvent(
            event_type=event_type.value,
            payload=payload,
            session_id=self.session_id,
            workflow_id=self.context.workflow_id,
            gsd_context=asdict(self.context),
            parent_event_id=parent_event_id,
            trace_id=self.trace_id
        )
        
        # Write to main events file
        self._write_event(event)
        
        # Write to session-specific file
        self._write_to_session(event)
        
        # Write to workflow-specific file if in workflow
        if self.context.workflow_id:
            self._write_to_workflow(event)
        
        # Export to OpenTelemetry if configured
        if os.environ.get("CLAUDE_CODE_ENABLE_TELEMETRY") == "1":
            self._export_otel(event)
        
        return event
    
    def _write_event(self, event: GSDEvent):
        """Append event to main log file."""
        with open(self.events_file, 'a') as f:
            f.write(event.to_json() + '\n')
    
    def _write_to_session(self, event: GSDEvent):
        """Write to session-specific log."""
        session_dir = self.log_dir / "sessions"
        session_dir.mkdir(exist_ok=True)
        session_file = session_dir / f"{self.session_id}.jsonl"
        with open(session_file, 'a') as f:
            f.write(event.to_json() + '\n')
    
    def _write_to_workflow(self, event: GSDEvent):
        """Write to workflow-specific log."""
        workflow_dir = self.log_dir / "workflows"
        workflow_dir.mkdir(exist_ok=True)
        workflow_file = workflow_dir / f"{self.context.workflow_id}.jsonl"
        with open(workflow_file, 'a') as f:
            f.write(event.to_json() + '\n')
    
    def _export_otel(self, event: GSDEvent):
        """Export event as OpenTelemetry span/log."""
        # This integrates with Claude Code's native OTEL export
        # Events are enriched and will appear alongside native events
        try:
            from opentelemetry import trace
            from opentelemetry.trace import Status, StatusCode
            
            tracer = trace.get_tracer("gsd")
            with tracer.start_as_current_span(event.event_type) as span:
                span.set_attribute("gsd.session_id", event.session_id)
                span.set_attribute("gsd.event_id", event.event_id)
                span.set_attribute("gsd.workflow_id", event.workflow_id or "")
                
                for key, value in (event.gsd_context or {}).items():
                    if value:
                        span.set_attribute(f"gsd.context.{key}", str(value))
                
                for key, value in event.payload.items():
                    span.set_attribute(f"gsd.payload.{key}", str(value)[:1000])
                    
        except ImportError:
            pass  # OTEL not installed, skip
    
    def push_parent(self, event_id: str):
        """Push event onto parent stack (for nested events)."""
        self._event_stack.append(event_id)
    
    def pop_parent(self) -> Optional[str]:
        """Pop event from parent stack."""
        return self._event_stack.pop() if self._event_stack else None
    
    def update_context(self, **kwargs):
        """Update current GSD context."""
        for key, value in kwargs.items():
            if hasattr(self.context, key):
                setattr(self.context, key, value)
        self.context.save()
    
    # Convenience methods for common events
    
    def log_command_start(self, command: str, args: dict = None) -> GSDEvent:
        """Log start of a GSD command."""
        self.update_context(command=command)
        event = self.log(EventType.COMMAND_INVOKED, {
            "command": command,
            "args": args or {},
        })
        self.push_parent(event.event_id)
        return event
    
    def log_command_complete(self, command: str, result: str = "success"):
        """Log completion of a GSD command."""
        self.pop_parent()
        return self.log(EventType.COMMAND_COMPLETED, {
            "command": command,
            "result": result
        })
    
    def log_agent_spawn(self, agent_name: str, task: str) -> GSDEvent:
        """Log spawning of a specialist agent."""
        self.update_context(agent=agent_name)
        event = self.log(EventType.AGENT_SPAWNED, {
            "agent": agent_name,
            "task": task,
        })
        self.push_parent(event.event_id)
        return event
    
    def log_agent_complete(self, agent_name: str, result: dict):
        """Log agent completion."""
        self.pop_parent()
        return self.log(EventType.AGENT_COMPLETED, {
            "agent": agent_name,
            "result": result
        })
    
    def log_task_start(self, task_id: str, task_name: str) -> GSDEvent:
        """Log start of task execution."""
        return self.log(EventType.TASK_STARTED, {
            "task_id": task_id,
            "task_name": task_name
        })
    
    def log_task_complete(self, task_id: str, verification_passed: bool, details: dict = None):
        """Log task completion with verification result."""
        return self.log(EventType.TASK_COMPLETED, {
            "task_id": task_id,
            "verification_passed": verification_passed,
            "details": details or {}
        })
    
    def log_plan_generated(self, plan_file: str, task_count: int, summary: str):
        """Log plan generation."""
        return self.log(EventType.PLAN_GENERATED, {
            "plan_file": plan_file,
            "task_count": task_count,
            "summary": summary
        })
    
    def log_plan_verified(self, passed: bool, issues: list = None):
        """Log plan verification result."""
        return self.log(EventType.PLAN_VERIFIED, {
            "passed": passed,
            "issues": issues or []
        })
    
    def log_error(self, error_type: str, message: str, recoverable: bool = True):
        """Log an error."""
        return self.log(EventType.ERROR_OCCURRED, {
            "error_type": error_type,
            "message": message,
            "recoverable": recoverable
        })
    
    def log_context_warning(self, usage_percent: float, action_taken: str = None):
        """Log context window warning."""
        return self.log(EventType.CONTEXT_WARNING, {
            "usage_percent": usage_percent,
            "action_taken": action_taken
        })


# Global logger instance
_logger: Optional[GSDLogger] = None

def get_logger() -> GSDLogger:
    """Get or create the global GSD logger."""
    global _logger
    if _logger is None:
        _logger = GSDLogger()
    return _logger
```

### Hook Implementations

**Pre-Tool Use Hook:**
```python
#!/usr/bin/env python3
# .gsd/hooks/pre_tool_use.py
"""
Hook that runs before each tool use.
Captures tool invocation for GSD tracing.
"""

import json
import sys
import os
from gsd_logger import get_logger, EventType

def main():
    # Claude Code passes hook context via stdin
    hook_input = json.loads(sys.stdin.read())
    
    logger = get_logger()
    
    # Extract tool information
    tool_name = hook_input.get("tool_name", "unknown")
    tool_input = hook_input.get("tool_input", {})
    
    # Detect GSD-specific patterns
    gsd_command = None
    if tool_name == "Bash":
        command = tool_input.get("command", "")
        # Check if this is a GSD command invocation
        if "/gsd:" in command or "gsd-" in command:
            gsd_command = command
    
    # Log the pre-tool event
    event = logger.log(EventType.TOOL_PRE_USE, {
        "tool_name": tool_name,
        "tool_input": tool_input,
        "gsd_command_detected": gsd_command,
        "session_id": hook_input.get("session_id"),
    })
    
    # If this looks like a GSD command, update context
    if gsd_command:
        logger.log_command_start(gsd_command)
    
    # Return continue signal (don't block)
    print(json.dumps({"continue": True}))

if __name__ == "__main__":
    main()
```

**Post-Tool Use Hook:**
```python
#!/usr/bin/env python3
# .gsd/hooks/post_tool_use.py
"""
Hook that runs after each tool use.
Captures tool results and detects GSD workflow events.
"""

import json
import sys
import re
from gsd_logger import get_logger, EventType

def main():
    hook_input = json.loads(sys.stdin.read())
    
    logger = get_logger()
    
    tool_name = hook_input.get("tool_name", "unknown")
    tool_output = hook_input.get("tool_output", "")
    exit_code = hook_input.get("exit_code", 0)
    duration_ms = hook_input.get("duration_ms", 0)
    
    # Log basic tool completion
    event = logger.log(EventType.TOOL_POST_USE, {
        "tool_name": tool_name,
        "exit_code": exit_code,
        "duration_ms": duration_ms,
        "output_length": len(str(tool_output)),
    })
    
    # Detect GSD-specific events from output patterns
    output_str = str(tool_output)
    
    # Detect plan generation
    if "PLAN.md" in output_str and "Created" in output_str:
        task_count = len(re.findall(r'<task\s+type=', output_str))
        logger.log_plan_generated(
            plan_file="PLAN.md",
            task_count=task_count,
            summary=output_str[:500]
        )
    
    # Detect phase transitions
    phase_match = re.search(r'Phase (\d+[.\d]*)[:\s]+(\w+)', output_str)
    if phase_match:
        logger.log(EventType.PHASE_STARTED, {
            "phase_number": phase_match.group(1),
            "phase_name": phase_match.group(2)
        })
    
    # Detect verification results
    if "✓" in output_str or "PASSED" in output_str.upper():
        logger.log(EventType.TASK_VERIFICATION, {
            "result": "passed",
            "output_snippet": output_str[:200]
        })
    elif "✗" in output_str or "FAILED" in output_str.upper():
        logger.log(EventType.TASK_VERIFICATION, {
            "result": "failed",
            "output_snippet": output_str[:200]
        })
    
    # Detect errors
    if exit_code != 0:
        logger.log_error(
            error_type="tool_failure",
            message=f"{tool_name} exited with code {exit_code}",
            recoverable=True
        )
    
    print(json.dumps({"continue": True}))

if __name__ == "__main__":
    main()
```

**Subagent Stop Hook:**
```python
#!/usr/bin/env python3
# .gsd/hooks/subagent_stop.py
"""
Hook that runs when a subagent completes.
Critical for tracking GSD's orchestrator → agent pattern.
"""

import json
import sys
from gsd_logger import get_logger, EventType

def main():
    hook_input = json.loads(sys.stdin.read())
    
    logger = get_logger()
    
    agent_name = hook_input.get("agent_name", "unknown")
    exit_reason = hook_input.get("exit_reason", "completed")
    output_summary = hook_input.get("output_summary", "")
    tokens_used = hook_input.get("tokens_used", 0)
    duration_ms = hook_input.get("duration_ms", 0)
    
    # Detect GSD agent types
    gsd_agent_type = None
    if "gsd-" in agent_name.lower():
        gsd_agent_type = agent_name.split("-", 1)[1] if "-" in agent_name else agent_name
    
    logger.log_agent_complete(agent_name, {
        "gsd_agent_type": gsd_agent_type,
        "exit_reason": exit_reason,
        "tokens_used": tokens_used,
        "duration_ms": duration_ms,
        "output_summary": output_summary[:1000]
    })
    
    print(json.dumps({"continue": True}))

if __name__ == "__main__":
    main()
```

**Session Start/End Hooks:**
```python
#!/usr/bin/env python3
# .gsd/hooks/session_start.py
"""Initialize GSD logging for a new session."""

import json
import sys
import os
import uuid
from gsd_logger import get_logger, EventType, GSDContext

def main():
    hook_input = json.loads(sys.stdin.read())
    
    # Generate session ID and set in environment
    session_id = f"sess_{uuid.uuid4().hex[:12]}"
    os.environ["GSD_SESSION_ID"] = session_id
    
    # Reset context
    context = GSDContext()
    context.save()
    
    logger = get_logger()
    logger.log(EventType.SESSION_START, {
        "working_directory": os.getcwd(),
        "gsd_version": _get_gsd_version(),
        "claude_code_version": hook_input.get("claude_code_version"),
    })
    
    print(json.dumps({"continue": True, "session_id": session_id}))

def _get_gsd_version():
    """Read GSD version from package.json if available."""
    try:
        import json
        with open(".gsd/package.json") as f:
            return json.load(f).get("version", "unknown")
    except:
        return "unknown"

if __name__ == "__main__":
    main()
```

```python
#!/usr/bin/env python3
# .gsd/hooks/session_end.py
"""Finalize GSD logging for a session."""

import json
import sys
from pathlib import Path
from gsd_logger import get_logger, EventType

def main():
    hook_input = json.loads(sys.stdin.read())
    
    logger = get_logger()
    
    # Calculate session statistics
    stats = _calculate_session_stats(logger.session_id)
    
    logger.log(EventType.SESSION_END, {
        "total_events": stats["total_events"],
        "commands_executed": stats["commands_executed"],
        "tasks_completed": stats["tasks_completed"],
        "tasks_failed": stats["tasks_failed"],
        "errors_encountered": stats["errors_encountered"],
        "total_duration_ms": stats["total_duration_ms"],
    })
    
    print(json.dumps({"continue": True}))

def _calculate_session_stats(session_id: str) -> dict:
    """Calculate statistics from session log."""
    session_file = Path(f".gsd/logs/sessions/{session_id}.jsonl")
    
    stats = {
        "total_events": 0,
        "commands_executed": 0,
        "tasks_completed": 0,
        "tasks_failed": 0,
        "errors_encountered": 0,
        "total_duration_ms": 0,
    }
    
    if not session_file.exists():
        return stats
    
    with open(session_file) as f:
        for line in f:
            event = json.loads(line)
            stats["total_events"] += 1
            
            event_type = event.get("event_type", "")
            payload = event.get("payload", {})
            
            if event_type == "gsd.command.completed":
                stats["commands_executed"] += 1
            elif event_type == "gsd.task.completed":
                if payload.get("verification_passed"):
                    stats["tasks_completed"] += 1
                else:
                    stats["tasks_failed"] += 1
            elif event_type == "gsd.error.occurred":
                stats["errors_encountered"] += 1
            
            if "duration_ms" in payload:
                stats["total_duration_ms"] += payload["duration_ms"]
    
    return stats

if __name__ == "__main__":
    main()
```

---

## Part 4: Integrating Logging into GSD Commands

GSD commands are markdown files with embedded instructions. To add logging, we need to instruct Claude to emit log events at key points.

### Example: Modifying `/gsd:plan-phase` Command

Add logging instructions to the command's workflow:

```markdown
<!-- In commands/gsd-plan-phase.md -->

---
name: gsd:plan-phase
description: Create detailed execution plan for a phase
argument-hint: "<phase-number>"
allowed-tools: [Read, Write, Bash, Glob, Grep, Task, AskUserQuestion]
---

## Logging Requirements

Before starting any work, emit a log event:
```bash
python -c "
from gsd_logger import get_logger, EventType
logger = get_logger()
logger.update_context(command='/gsd:plan-phase', phase='{{PHASE_NUMBER}}')
logger.log_command_start('/gsd:plan-phase', {'phase': '{{PHASE_NUMBER}}'})
"
```

## Phase Planning Workflow

1. **Load Context**
   - Read ROADMAP.md to understand phase goals
   - Read CONTEXT.md for project decisions
   - Read any existing research for this phase
   
   After loading, log context event:
   ```bash
   python -c "
   from gsd_logger import get_logger, EventType
   logger = get_logger()
   logger.log(EventType.CONTEXT_LOADED, {
       'files_loaded': ['ROADMAP.md', 'CONTEXT.md'],
       'phase': '{{PHASE_NUMBER}}'
   })
   "
   ```

2. **Spawn Researcher (if needed)**
   
   Before spawning:
   ```bash
   python -c "
   from gsd_logger import get_logger
   get_logger().log_agent_spawn('gsd-phase-researcher', 'Research phase {{PHASE_NUMBER}} requirements')
   "
   ```
   
   [Spawn gsd-phase-researcher agent]
   
   After completion:
   ```bash
   python -c "
   from gsd_logger import get_logger
   get_logger().log_agent_complete('gsd-phase-researcher', {'status': 'completed'})
   "
   ```

3. **Generate Plan**
   
   Create PLAN.md with tasks...
   
   After generation:
   ```bash
   python -c "
   from gsd_logger import get_logger
   import re
   with open('.planning/phase-{{PHASE_NUMBER}}/PLAN.md') as f:
       content = f.read()
   task_count = len(re.findall(r'<task\s+type=', content))
   get_logger().log_plan_generated(
       'PLAN.md',
       task_count,
       content[:500]
   )
   "
   ```

4. **Verify Plan**
   
   Spawn plan checker...
   
   Log verification result:
   ```bash
   python -c "
   from gsd_logger import get_logger
   # Assume VERIFICATION_PASSED and ISSUES are set
   get_logger().log_plan_verified(
       passed={{VERIFICATION_PASSED}},
       issues={{ISSUES}}
   )
   "
   ```

5. **Complete**
   
   ```bash
   python -c "
   from gsd_logger import get_logger
   get_logger().log_command_complete('/gsd:plan-phase', 'success')
   "
   ```
```

### Alternative: Logging via Workflow Prompts

Instead of bash commands, instruct agents to structure their output for parsing:

```markdown
## Output Format

When completing actions, always output a structured log block:

<gsd_log>
{
  "event": "task_completed",
  "task_id": "task_003",
  "task_name": "Create login endpoint",
  "verification_passed": true,
  "details": "curl -X POST localhost:3000/api/auth/login returned 200"
}
</gsd_log>

The post_tool_use hook will parse these blocks and create proper events.
```

Then update the post-tool hook to parse these:

```python
# In post_tool_use.py
import re

# Look for structured log blocks
log_blocks = re.findall(r'<gsd_log>(.*?)</gsd_log>', output_str, re.DOTALL)
for block in log_blocks:
    try:
        log_data = json.loads(block)
        event_type = EventType[f"TASK_{log_data['event'].upper()}"]
        logger.log(event_type, log_data)
    except:
        pass  # Malformed log block
```

---

## Part 5: Log Storage & Analysis

### Local Analysis Tools

**Log Query Script:**
```python
#!/usr/bin/env python3
# .gsd/tools/query_logs.py
"""Query and analyze GSD logs."""

import json
import argparse
from pathlib import Path
from datetime import datetime
from collections import defaultdict

def load_events(log_file: Path) -> list:
    """Load events from JSONL file."""
    events = []
    with open(log_file) as f:
        for line in f:
            events.append(json.loads(line))
    return events

def filter_events(events: list, event_type: str = None, session_id: str = None) -> list:
    """Filter events by criteria."""
    filtered = events
    
    if event_type:
        filtered = [e for e in filtered if event_type in e.get("event_type", "")]
    
    if session_id:
        filtered = [e for e in filtered if e.get("session_id") == session_id]
    
    return filtered

def calculate_stats(events: list) -> dict:
    """Calculate statistics from events."""
    stats = {
        "total_events": len(events),
        "event_types": defaultdict(int),
        "commands": defaultdict(int),
        "agents": defaultdict(lambda: {"spawned": 0, "completed": 0, "errors": 0}),
        "tasks": {"completed": 0, "failed": 0, "total": 0},
        "errors": [],
    }
    
    for event in events:
        event_type = event.get("event_type", "unknown")
        stats["event_types"][event_type] += 1
        
        payload = event.get("payload", {})
        context = event.get("gsd_context", {})
        
        if event_type == "gsd.command.invoked":
            stats["commands"][payload.get("command", "unknown")] += 1
        
        elif event_type == "gsd.agent.spawned":
            stats["agents"][payload.get("agent", "unknown")]["spawned"] += 1
        
        elif event_type == "gsd.agent.completed":
            stats["agents"][payload.get("agent", "unknown")]["completed"] += 1
        
        elif event_type == "gsd.task.completed":
            stats["tasks"]["total"] += 1
            if payload.get("verification_passed"):
                stats["tasks"]["completed"] += 1
            else:
                stats["tasks"]["failed"] += 1
        
        elif event_type == "gsd.error.occurred":
            stats["errors"].append({
                "timestamp": event.get("timestamp"),
                "type": payload.get("error_type"),
                "message": payload.get("message")
            })
    
    return stats

def print_timeline(events: list, limit: int = 50):
    """Print event timeline."""
    print("\n📅 Event Timeline")
    print("=" * 80)
    
    for event in events[-limit:]:
        ts = event.get("timestamp", "")[:19]
        event_type = event.get("event_type", "unknown").replace("gsd.", "")
        context = event.get("gsd_context", {})
        
        # Icon based on event type
        icon = "📋"
        if "error" in event_type:
            icon = "❌"
        elif "completed" in event_type:
            icon = "✅"
        elif "started" in event_type:
            icon = "🚀"
        elif "spawned" in event_type:
            icon = "🤖"
        
        print(f"{ts} {icon} {event_type}")
        
        # Show relevant payload
        payload = event.get("payload", {})
        if "command" in payload:
            print(f"           Command: {payload['command']}")
        if "agent" in payload:
            print(f"           Agent: {payload['agent']}")
        if "task_name" in payload:
            print(f"           Task: {payload['task_name']}")

def main():
    parser = argparse.ArgumentParser(description="Query GSD logs")
    parser.add_argument("--session", help="Filter by session ID")
    parser.add_argument("--type", help="Filter by event type")
    parser.add_argument("--stats", action="store_true", help="Show statistics")
    parser.add_argument("--timeline", action="store_true", help="Show timeline")
    parser.add_argument("--errors", action="store_true", help="Show errors only")
    parser.add_argument("--file", default=".gsd/logs/events.jsonl", help="Log file path")
    
    args = parser.parse_args()
    
    events = load_events(Path(args.file))
    events = filter_events(events, args.type, args.session)
    
    if args.errors:
        events = [e for e in events if "error" in e.get("event_type", "")]
    
    if args.stats:
        stats = calculate_stats(events)
        print("\n📊 GSD Log Statistics")
        print("=" * 80)
        print(f"Total Events: {stats['total_events']}")
        print(f"\nEvent Types:")
        for et, count in sorted(stats['event_types'].items()):
            print(f"  {et}: {count}")
        print(f"\nCommands Executed:")
        for cmd, count in stats['commands'].items():
            print(f"  {cmd}: {count}")
        print(f"\nTasks: {stats['tasks']['completed']}/{stats['tasks']['total']} passed")
        if stats['errors']:
            print(f"\nErrors ({len(stats['errors'])}):")
            for err in stats['errors'][-5:]:
                print(f"  [{err['timestamp']}] {err['type']}: {err['message']}")
    
    if args.timeline:
        print_timeline(events)

if __name__ == "__main__":
    main()
```

### Workflow Visualization

```python
#!/usr/bin/env python3
# .gsd/tools/visualize_workflow.py
"""Generate workflow visualization from logs."""

import json
from pathlib import Path

def generate_mermaid(events: list) -> str:
    """Generate Mermaid diagram from events."""
    lines = ["flowchart TD"]
    
    nodes = {}
    edges = []
    
    for event in events:
        event_id = event.get("event_id", "")[:8]
        parent_id = event.get("parent_event_id", "")[:8] if event.get("parent_event_id") else None
        event_type = event.get("event_type", "").split(".")[-1]
        payload = event.get("payload", {})
        
        # Create node
        label = event_type
        if "command" in payload:
            label = payload["command"]
        elif "agent" in payload:
            label = payload["agent"]
        elif "task_name" in payload:
            label = payload["task_name"][:30]
        
        # Style based on type
        style = ""
        if "error" in event_type:
            style = ":::error"
        elif "completed" in event_type:
            style = ":::success"
        elif "spawned" in event_type:
            style = ":::agent"
        
        nodes[event_id] = f'{event_id}["{label}"]{style}'
        
        if parent_id and parent_id in nodes:
            edges.append(f"{parent_id} --> {event_id}")
    
    lines.extend(nodes.values())
    lines.extend(edges)
    
    # Add styles
    lines.append("classDef error fill:#f96,stroke:#333")
    lines.append("classDef success fill:#9f6,stroke:#333")
    lines.append("classDef agent fill:#69f,stroke:#333")
    
    return "\n    ".join(lines)

def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--session", required=True, help="Session ID")
    args = parser.parse_args()
    
    log_file = Path(f".gsd/logs/sessions/{args.session}.jsonl")
    events = [json.loads(line) for line in open(log_file)]
    
    mermaid = generate_mermaid(events)
    
    # Output as markdown
    print(f"```mermaid\n{mermaid}\n```")

if __name__ == "__main__":
    main()
```

---

## Part 6: Integration with External Observability Platforms

### Option 1: Grafana Cloud (Free Tier Available)

```bash
# Setup script
export CLAUDE_CODE_ENABLE_TELEMETRY=1
export OTEL_METRICS_EXPORTER=otlp
export OTEL_LOGS_EXPORTER=otlp
export OTEL_EXPORTER_OTLP_PROTOCOL="http/protobuf"
export OTEL_EXPORTER_OTLP_ENDPOINT="https://otlp-gateway-prod-us-central-0.grafana.net/otlp"
export OTEL_EXPORTER_OTLP_HEADERS="Authorization=Basic $(echo -n '<instance_id>:<api_key>' | base64)"
```

### Option 2: Arize Phoenix (Open Source, Local)

```bash
# Start Phoenix locally
pip install arize-phoenix
phoenix serve

# Configure GSD to export
export OTEL_EXPORTER_OTLP_ENDPOINT="http://localhost:6006"
```

### Option 3: LangSmith Integration

Use the hooks-based approach from LangChain:

```json
// .claude/settings.json
{
  "hooks": {
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "bash ~/.claude/hooks/langsmith_export.sh"
          }
        ]
      }
    ]
  }
}
```

```bash
#!/bin/bash
# ~/.claude/hooks/langsmith_export.sh

# Read session log and export to LangSmith
python -c "
import os
from langsmith import Client

client = Client()
session_id = os.environ.get('GSD_SESSION_ID')
log_file = f'.gsd/logs/sessions/{session_id}.jsonl'

# Export as LangSmith run
# ... implementation
"
```

### Option 4: Self-Hosted with Docker Compose

```yaml
# docker-compose.yml for GSD observability stack
version: '3.8'

services:
  otel-collector:
    image: otel/opentelemetry-collector:latest
    ports:
      - "4317:4317"   # OTLP gRPC
      - "4318:4318"   # OTLP HTTP
    volumes:
      - ./otel-config.yaml:/etc/otel/config.yaml
    command: ["--config", "/etc/otel/config.yaml"]

  jaeger:
    image: jaegertracing/all-in-one:latest
    ports:
      - "16686:16686"  # UI
      - "14250:14250"  # gRPC
    environment:
      - COLLECTOR_OTLP_ENABLED=true

  prometheus:
    image: prom/prometheus:latest
    ports:
      - "9090:9090"
    volumes:
      - ./prometheus.yml:/etc/prometheus/prometheus.yml

  grafana:
    image: grafana/grafana:latest
    ports:
      - "3000:3000"
    environment:
      - GF_SECURITY_ADMIN_PASSWORD=admin
    volumes:
      - grafana-storage:/var/lib/grafana

volumes:
  grafana-storage:
```

---

## Part 7: Connecting Logs to Benchmarking

### Using Logs for Automated Evaluation

```python
# benchmark_from_logs.py
"""
Extract benchmark metrics from GSD logs.
"""

from pathlib import Path
import json
from dataclasses import dataclass
from typing import List
import statistics

@dataclass
class BenchmarkRun:
    session_id: str
    task_completion_rate: float
    avg_task_duration_ms: float
    error_count: int
    context_warnings: int
    total_tokens: int
    plan_verification_rate: float

def extract_benchmark_metrics(session_id: str) -> BenchmarkRun:
    """Extract benchmark-relevant metrics from session log."""
    log_file = Path(f".gsd/logs/sessions/{session_id}.jsonl")
    events = [json.loads(line) for line in open(log_file)]
    
    tasks_completed = 0
    tasks_failed = 0
    task_durations = []
    errors = 0
    context_warnings = 0
    tokens = 0
    plans_verified = 0
    plans_total = 0
    
    for event in events:
        event_type = event.get("event_type", "")
        payload = event.get("payload", {})
        
        if event_type == "gsd.task.completed":
            if payload.get("verification_passed"):
                tasks_completed += 1
            else:
                tasks_failed += 1
            if "duration_ms" in payload:
                task_durations.append(payload["duration_ms"])
        
        elif event_type == "gsd.error.occurred":
            errors += 1
        
        elif event_type == "gsd.context.warning":
            context_warnings += 1
        
        elif event_type == "gsd.plan.verified":
            plans_total += 1
            if payload.get("passed"):
                plans_verified += 1
        
        if "tokens_used" in payload:
            tokens += payload["tokens_used"]
    
    total_tasks = tasks_completed + tasks_failed
    
    return BenchmarkRun(
        session_id=session_id,
        task_completion_rate=tasks_completed / total_tasks if total_tasks > 0 else 0,
        avg_task_duration_ms=statistics.mean(task_durations) if task_durations else 0,
        error_count=errors,
        context_warnings=context_warnings,
        total_tokens=tokens,
        plan_verification_rate=plans_verified / plans_total if plans_total > 0 else 0,
    )

def compare_runs(gsd_runs: List[BenchmarkRun], baseline_runs: List[BenchmarkRun]) -> dict:
    """Compare GSD vs baseline benchmark runs."""
    
    def avg(runs, attr):
        return statistics.mean(getattr(r, attr) for r in runs)
    
    return {
        "task_completion_rate": {
            "gsd": avg(gsd_runs, "task_completion_rate"),
            "baseline": avg(baseline_runs, "task_completion_rate"),
        },
        "avg_task_duration_ms": {
            "gsd": avg(gsd_runs, "avg_task_duration_ms"),
            "baseline": avg(baseline_runs, "avg_task_duration_ms"),
        },
        "error_rate": {
            "gsd": avg(gsd_runs, "error_count"),
            "baseline": avg(baseline_runs, "error_count"),
        },
        "context_health": {
            "gsd": avg(gsd_runs, "context_warnings"),
            "baseline": avg(baseline_runs, "context_warnings"),
        },
    }
```

### CI/CD Integration

```yaml
# .github/workflows/gsd-benchmark.yml
name: GSD Benchmark

on:
  push:
    paths:
      - 'commands/**'
      - 'workflows/**'
      - 'agents/**'

jobs:
  benchmark:
    runs-on: ubuntu-latest
    
    steps:
      - uses: actions/checkout@v4
      
      - name: Setup Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'
      
      - name: Install dependencies
        run: pip install -r requirements-benchmark.txt
      
      - name: Run benchmark suite
        env:
          ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}
          GSD_BENCHMARK_MODE: "true"
        run: |
          python run_benchmarks.py --suite regression --runs 3
      
      - name: Extract metrics from logs
        run: |
          python .gsd/tools/query_logs.py --stats > benchmark_stats.txt
          python benchmark_from_logs.py --output benchmark_results.json
      
      - name: Compare with baseline
        run: |
          python compare_benchmark.py \
            --current benchmark_results.json \
            --baseline baseline_results.json \
            --threshold 0.05
      
      - name: Upload logs as artifact
        uses: actions/upload-artifact@v4
        with:
          name: gsd-logs-${{ github.sha }}
          path: .gsd/logs/
      
      - name: Post results to PR
        if: github.event_name == 'pull_request'
        uses: actions/github-script@v7
        with:
          script: |
            const fs = require('fs');
            const stats = fs.readFileSync('benchmark_stats.txt', 'utf8');
            github.rest.issues.createComment({
              issue_number: context.issue.number,
              owner: context.repo.owner,
              repo: context.repo.repo,
              body: `## 📊 GSD Benchmark Results\n\`\`\`\n${stats}\n\`\`\``
            });
```

---

## Part 8: Implementation Checklist

### Phase 1: Basic Infrastructure (Day 1-2)

- [ ] Create `.gsd/hooks/` directory structure
- [ ] Implement `gsd_logger.py` core module
- [ ] Create `pre_tool_use.py` hook
- [ ] Create `post_tool_use.py` hook
- [ ] Create `session_start.py` and `session_end.py` hooks
- [ ] Configure `.claude/settings.json` with hooks
- [ ] Test basic event capture

### Phase 2: GSD-Specific Events (Day 3-4)

- [ ] Implement `subagent_stop.py` hook
- [ ] Add GSD command detection to hooks
- [ ] Create context state tracking
- [ ] Add plan generation event capture
- [ ] Add verification result capture
- [ ] Add phase transition capture

### Phase 3: Analysis Tools (Day 5-6)

- [ ] Create `query_logs.py` tool
- [ ] Create `visualize_workflow.py` tool
- [ ] Build session statistics calculator
- [ ] Create error analysis report

### Phase 4: External Integration (Day 7-8)

- [ ] Choose observability backend (Grafana/Phoenix/LangSmith)
- [ ] Configure OTEL export
- [ ] Build dashboards
- [ ] Set up alerting for errors

### Phase 5: Benchmark Connection (Day 9-10)

- [ ] Create `benchmark_from_logs.py`
- [ ] Integrate with CI/CD
- [ ] Create baseline comparison tooling
- [ ] Document metrics and thresholds

---

## Conclusion

This logging infrastructure provides the foundation for:

1. **Debugging** - See exactly what happened when something goes wrong
2. **Verification** - Confirm GSD follows its intended workflow
3. **Benchmarking** - Extract quantitative metrics for comparison
4. **Optimization** - Identify bottlenecks and inefficiencies

The key insight is that GSD needs **semantic logging** beyond what Claude Code provides natively. Claude Code knows about tools; GSD knows about commands, workflows, phases, and verification loops. By enriching Claude Code's hooks with GSD-specific context, you get observability at both layers.

**Start with local JSONL files** for immediate value, then graduate to OpenTelemetry backends as your needs grow. The event schema is designed to work with both approaches.
