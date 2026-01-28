#!/usr/bin/env python3
"""
GSD Logging Module

Author: David Sienkowski
GitHub: https://github.com/davesienkowski

Provides structured logging for GSD workflows with context enrichment.
This is the core module that all hooks import from.

Usage:
    from gsd_logger import get_logger, EventType
    
    logger = get_logger()
    logger.log_command_start('/gsd:plan-phase', {'phase': '2.0'})
    logger.log_task_complete('task_003', verification_passed=True)
"""

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, List, Dict
from dataclasses import dataclass, asdict, field
from enum import Enum
import threading


class EventType(Enum):
    """All GSD event types for structured logging."""
    
    # Session lifecycle
    SESSION_START = "gsd.session.start"
    SESSION_END = "gsd.session.end"
    SESSION_PAUSE = "gsd.session.pause"
    SESSION_RESUME = "gsd.session.resume"
    
    # Command lifecycle
    COMMAND_INVOKED = "gsd.command.invoked"
    COMMAND_COMPLETED = "gsd.command.completed"
    COMMAND_FAILED = "gsd.command.failed"
    
    # Workflow events
    WORKFLOW_START = "gsd.workflow.start"
    WORKFLOW_TRANSITION = "gsd.workflow.transition"
    WORKFLOW_COMPLETE = "gsd.workflow.complete"
    WORKFLOW_FAILED = "gsd.workflow.failed"
    
    # Agent events (orchestrator pattern)
    AGENT_SPAWNED = "gsd.agent.spawned"
    AGENT_COMPLETED = "gsd.agent.completed"
    AGENT_ERROR = "gsd.agent.error"
    AGENT_TIMEOUT = "gsd.agent.timeout"
    
    # Planning events
    PLAN_GENERATED = "gsd.plan.generated"
    PLAN_VERIFIED = "gsd.plan.verified"
    PLAN_REVISION_REQUESTED = "gsd.plan.revision_requested"
    PLAN_APPROVED = "gsd.plan.approved"
    PLAN_REJECTED = "gsd.plan.rejected"
    
    # Task events
    TASK_STARTED = "gsd.task.started"
    TASK_COMPLETED = "gsd.task.completed"
    TASK_FAILED = "gsd.task.failed"
    TASK_SKIPPED = "gsd.task.skipped"
    TASK_VERIFICATION = "gsd.task.verification"
    TASK_RETRY = "gsd.task.retry"
    
    # Phase events
    PHASE_STARTED = "gsd.phase.started"
    PHASE_COMPLETED = "gsd.phase.completed"
    PHASE_FAILED = "gsd.phase.failed"
    
    # Milestone events
    MILESTONE_STARTED = "gsd.milestone.started"
    MILESTONE_COMPLETED = "gsd.milestone.completed"
    MILESTONE_FAILED = "gsd.milestone.failed"
    
    # Research events
    RESEARCH_STARTED = "gsd.research.started"
    RESEARCH_COMPLETED = "gsd.research.completed"
    RESEARCH_FINDING = "gsd.research.finding"
    
    # Context management events
    CONTEXT_LOADED = "gsd.context.loaded"
    CONTEXT_COMPACTED = "gsd.context.compacted"
    CONTEXT_WARNING = "gsd.context.warning"
    CONTEXT_OVERFLOW = "gsd.context.overflow"
    
    # Tool events (enriched from Claude Code)
    TOOL_PRE_USE = "gsd.tool.pre_use"
    TOOL_POST_USE = "gsd.tool.post_use"
    TOOL_BLOCKED = "gsd.tool.blocked"
    
    # File events
    FILE_CREATED = "gsd.file.created"
    FILE_MODIFIED = "gsd.file.modified"
    FILE_DELETED = "gsd.file.deleted"
    
    # Error events
    ERROR_OCCURRED = "gsd.error.occurred"
    ERROR_RECOVERED = "gsd.error.recovered"
    ERROR_FATAL = "gsd.error.fatal"
    
    # Checkpoint events
    CHECKPOINT_CREATED = "gsd.checkpoint.created"
    CHECKPOINT_RESTORED = "gsd.checkpoint.restored"
    
    # User interaction events
    USER_INPUT_REQUESTED = "gsd.user.input_requested"
    USER_INPUT_RECEIVED = "gsd.user.input_received"
    USER_DECISION = "gsd.user.decision"


@dataclass
class GSDContext:
    """
    Current GSD execution context for event enrichment.
    
    This tracks where we are in the GSD workflow hierarchy:
    Project → Milestone → Phase → Task
    """
    command: Optional[str] = None
    project: Optional[str] = None
    milestone: Optional[str] = None
    phase: Optional[str] = None
    phase_number: Optional[str] = None
    task_id: Optional[str] = None
    agent: Optional[str] = None
    workflow_id: Optional[str] = None
    mode: Optional[str] = None  # 'yolo', 'interactive', 'quick'
    
    @classmethod
    def load(cls, state_dir: Path = None) -> "GSDContext":
        """Load current context from state file."""
        state_dir = state_dir or Path(".gsd/state")
        state_file = state_dir / "current_context.json"
        
        if state_file.exists():
            try:
                with open(state_file) as f:
                    data = json.load(f)
                    return cls(**{k: v for k, v in data.items() if hasattr(cls, k)})
            except (json.JSONDecodeError, TypeError):
                pass
        return cls()
    
    def save(self, state_dir: Path = None):
        """Persist current context to state file."""
        state_dir = state_dir or Path(".gsd/state")
        state_dir.mkdir(parents=True, exist_ok=True)
        state_file = state_dir / "current_context.json"
        
        with open(state_file, 'w') as f:
            json.dump(asdict(self), f, indent=2)
    
    def to_dict(self) -> dict:
        """Convert to dictionary, excluding None values."""
        return {k: v for k, v in asdict(self).items() if v is not None}


@dataclass
class GSDEvent:
    """
    Structured GSD event.
    
    All events follow this schema for consistent processing and analysis.
    """
    event_type: str
    payload: dict
    timestamp: str = None
    event_id: str = None
    session_id: str = None
    workflow_id: str = None
    gsd_context: dict = None
    parent_event_id: str = None
    trace_id: str = None
    duration_ms: int = None
    
    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now(timezone.utc).isoformat()
        if self.event_id is None:
            self.event_id = f"evt_{uuid.uuid4().hex[:12]}"
        if self.session_id is None:
            self.session_id = os.environ.get("GSD_SESSION_ID", f"sess_{uuid.uuid4().hex[:8]}")
    
    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        result = {
            "timestamp": self.timestamp,
            "event_id": self.event_id,
            "event_type": self.event_type,
            "session_id": self.session_id,
            "payload": self.payload,
        }
        
        # Only include optional fields if they have values
        if self.workflow_id:
            result["workflow_id"] = self.workflow_id
        if self.gsd_context:
            result["gsd_context"] = self.gsd_context
        if self.parent_event_id:
            result["parent_event_id"] = self.parent_event_id
        if self.trace_id:
            result["trace_id"] = self.trace_id
        if self.duration_ms is not None:
            result["duration_ms"] = self.duration_ms
            
        return result
    
    def to_json(self) -> str:
        """Serialize to JSON string."""
        return json.dumps(self.to_dict(), default=str)


class GSDLogger:
    """
    Central logging facility for GSD.
    
    Writes to multiple destinations:
    - Local JSONL files (always)
    - OpenTelemetry (if configured)
    - Stdout (if debug mode)
    
    Thread-safe for concurrent agent execution.
    """
    
    def __init__(self, log_dir: Path = None, debug: bool = None):
        self.log_dir = Path(log_dir) if log_dir else Path(".gsd/logs")
        self.log_dir.mkdir(parents=True, exist_ok=True)
        
        self.debug = debug if debug is not None else os.environ.get("GSD_DEBUG", "").lower() == "true"
        
        # Main events file
        self.events_file = self.log_dir / "events.jsonl"
        
        # Session management
        self.session_id = os.environ.get("GSD_SESSION_ID")
        if not self.session_id:
            self.session_id = f"sess_{uuid.uuid4().hex[:12]}"
            os.environ["GSD_SESSION_ID"] = self.session_id
        
        # Trace ID for correlating related events
        self.trace_id = os.environ.get("GSD_TRACE_ID")
        if not self.trace_id:
            self.trace_id = f"trace_{uuid.uuid4().hex[:16]}"
            os.environ["GSD_TRACE_ID"] = self.trace_id
        
        # Load current context
        self.context = GSDContext.load()
        
        # Stack for tracking parent events (for nested operations)
        self._event_stack: List[str] = []
        self._stack_lock = threading.Lock()
        
        # Timing tracking
        self._timers: Dict[str, datetime] = {}
        
        # OpenTelemetry tracer (lazy loaded)
        self._tracer = None
    
    def log(
        self,
        event_type: EventType,
        payload: dict,
        parent_event_id: str = None,
        duration_ms: int = None
    ) -> GSDEvent:
        """
        Log a GSD event.
        
        Args:
            event_type: The type of event (from EventType enum)
            payload: Event-specific data
            parent_event_id: ID of parent event (auto-detected if not provided)
            duration_ms: Duration in milliseconds (for completed events)
            
        Returns:
            The created GSDEvent
        """
        # Auto-detect parent from stack if not provided
        if parent_event_id is None:
            with self._stack_lock:
                if self._event_stack:
                    parent_event_id = self._event_stack[-1]
        
        event = GSDEvent(
            event_type=event_type.value,
            payload=payload,
            session_id=self.session_id,
            workflow_id=self.context.workflow_id,
            gsd_context=self.context.to_dict() if any(asdict(self.context).values()) else None,
            parent_event_id=parent_event_id,
            trace_id=self.trace_id,
            duration_ms=duration_ms
        )
        
        # Write to all destinations
        self._write_event(event)
        self._write_to_session(event)
        
        if self.context.workflow_id:
            self._write_to_workflow(event)
        
        # Debug output
        if self.debug:
            self._print_debug(event)
        
        # OpenTelemetry export
        if os.environ.get("CLAUDE_CODE_ENABLE_TELEMETRY") == "1":
            self._export_otel(event)
        
        return event
    
    def _write_event(self, event: GSDEvent):
        """Append event to main log file (thread-safe)."""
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
    
    def _print_debug(self, event: GSDEvent):
        """Print debug output to stderr."""
        import sys
        
        # Icon based on event type
        icons = {
            "error": "❌",
            "failed": "❌",
            "completed": "✅",
            "started": "🚀",
            "spawned": "🤖",
            "verified": "✔️",
            "warning": "⚠️",
            "generated": "📝",
        }
        
        icon = "📋"
        for key, emoji in icons.items():
            if key in event.event_type:
                icon = emoji
                break
        
        short_type = event.event_type.replace("gsd.", "")
        print(f"[GSD] {icon} {short_type}: {json.dumps(event.payload, default=str)[:100]}", file=sys.stderr)
    
    def _export_otel(self, event: GSDEvent):
        """Export event as OpenTelemetry span."""
        try:
            if self._tracer is None:
                from opentelemetry import trace
                self._tracer = trace.get_tracer("gsd", "1.0.0")
            
            with self._tracer.start_as_current_span(event.event_type) as span:
                span.set_attribute("gsd.session_id", event.session_id)
                span.set_attribute("gsd.event_id", event.event_id)
                
                if event.workflow_id:
                    span.set_attribute("gsd.workflow_id", event.workflow_id)
                
                if event.gsd_context:
                    for key, value in event.gsd_context.items():
                        span.set_attribute(f"gsd.context.{key}", str(value))
                
                for key, value in event.payload.items():
                    # Truncate long values
                    str_value = str(value)[:1000] if value else ""
                    span.set_attribute(f"gsd.payload.{key}", str_value)
                    
        except ImportError:
            pass  # OpenTelemetry not installed
        except Exception as e:
            if self.debug:
                print(f"[GSD] OTEL export error: {e}", file=sys.stderr)
    
    # =========================================================================
    # Context Management
    # =========================================================================
    
    def update_context(self, **kwargs):
        """Update current GSD context."""
        for key, value in kwargs.items():
            if hasattr(self.context, key):
                setattr(self.context, key, value)
        self.context.save()
    
    def clear_context(self):
        """Reset context to empty state."""
        self.context = GSDContext()
        self.context.save()
    
    # =========================================================================
    # Event Stack (for parent-child relationships)
    # =========================================================================
    
    def push_parent(self, event_id: str):
        """Push event onto parent stack."""
        with self._stack_lock:
            self._event_stack.append(event_id)
    
    def pop_parent(self) -> Optional[str]:
        """Pop event from parent stack."""
        with self._stack_lock:
            return self._event_stack.pop() if self._event_stack else None
    
    # =========================================================================
    # Timing Helpers
    # =========================================================================
    
    def start_timer(self, timer_id: str):
        """Start a named timer."""
        self._timers[timer_id] = datetime.now(timezone.utc)
    
    def stop_timer(self, timer_id: str) -> Optional[int]:
        """Stop timer and return duration in milliseconds."""
        if timer_id in self._timers:
            start = self._timers.pop(timer_id)
            delta = datetime.now(timezone.utc) - start
            return int(delta.total_seconds() * 1000)
        return None
    
    # =========================================================================
    # Convenience Methods - Session
    # =========================================================================
    
    def log_session_start(self, metadata: dict = None) -> GSDEvent:
        """Log session start."""
        return self.log(EventType.SESSION_START, {
            "working_directory": os.getcwd(),
            "gsd_version": self._get_gsd_version(),
            "python_version": self._get_python_version(),
            **(metadata or {})
        })
    
    def log_session_end(self, stats: dict = None) -> GSDEvent:
        """Log session end with statistics."""
        return self.log(EventType.SESSION_END, stats or {})
    
    # =========================================================================
    # Convenience Methods - Commands
    # =========================================================================
    
    def log_command_start(self, command: str, args: dict = None) -> GSDEvent:
        """Log start of a GSD command."""
        self.update_context(command=command)
        self.start_timer(f"command:{command}")
        
        event = self.log(EventType.COMMAND_INVOKED, {
            "command": command,
            "args": args or {},
        })
        self.push_parent(event.event_id)
        return event
    
    def log_command_complete(self, command: str, result: str = "success", details: dict = None) -> GSDEvent:
        """Log completion of a GSD command."""
        self.pop_parent()
        duration = self.stop_timer(f"command:{command}")
        
        return self.log(EventType.COMMAND_COMPLETED, {
            "command": command,
            "result": result,
            **(details or {})
        }, duration_ms=duration)
    
    def log_command_failed(self, command: str, error: str, details: dict = None) -> GSDEvent:
        """Log command failure."""
        self.pop_parent()
        duration = self.stop_timer(f"command:{command}")
        
        return self.log(EventType.COMMAND_FAILED, {
            "command": command,
            "error": error,
            **(details or {})
        }, duration_ms=duration)
    
    # =========================================================================
    # Convenience Methods - Agents
    # =========================================================================
    
    def log_agent_spawn(self, agent_name: str, task: str, context: dict = None) -> GSDEvent:
        """Log spawning of a specialist agent."""
        self.update_context(agent=agent_name)
        self.start_timer(f"agent:{agent_name}")
        
        event = self.log(EventType.AGENT_SPAWNED, {
            "agent": agent_name,
            "task": task,
            "context": context or {}
        })
        self.push_parent(event.event_id)
        return event
    
    def log_agent_complete(self, agent_name: str, result: dict = None) -> GSDEvent:
        """Log agent completion."""
        self.pop_parent()
        duration = self.stop_timer(f"agent:{agent_name}")
        
        return self.log(EventType.AGENT_COMPLETED, {
            "agent": agent_name,
            "result": result or {}
        }, duration_ms=duration)
    
    def log_agent_error(self, agent_name: str, error: str, recoverable: bool = True) -> GSDEvent:
        """Log agent error."""
        self.pop_parent()
        duration = self.stop_timer(f"agent:{agent_name}")
        
        return self.log(EventType.AGENT_ERROR, {
            "agent": agent_name,
            "error": error,
            "recoverable": recoverable
        }, duration_ms=duration)
    
    # =========================================================================
    # Convenience Methods - Tasks
    # =========================================================================
    
    def log_task_start(self, task_id: str, task_name: str, metadata: dict = None) -> GSDEvent:
        """Log start of task execution."""
        self.update_context(task_id=task_id)
        self.start_timer(f"task:{task_id}")
        
        return self.log(EventType.TASK_STARTED, {
            "task_id": task_id,
            "task_name": task_name,
            **(metadata or {})
        })
    
    def log_task_complete(
        self, 
        task_id: str, 
        verification_passed: bool, 
        verification_output: str = None,
        details: dict = None
    ) -> GSDEvent:
        """Log task completion with verification result."""
        duration = self.stop_timer(f"task:{task_id}")
        
        return self.log(EventType.TASK_COMPLETED, {
            "task_id": task_id,
            "verification_passed": verification_passed,
            "verification_output": verification_output,
            **(details or {})
        }, duration_ms=duration)
    
    def log_task_failed(self, task_id: str, error: str, details: dict = None) -> GSDEvent:
        """Log task failure."""
        duration = self.stop_timer(f"task:{task_id}")
        
        return self.log(EventType.TASK_FAILED, {
            "task_id": task_id,
            "error": error,
            **(details or {})
        }, duration_ms=duration)
    
    # =========================================================================
    # Convenience Methods - Plans
    # =========================================================================
    
    def log_plan_generated(
        self, 
        plan_file: str, 
        task_count: int, 
        summary: str = None,
        metadata: dict = None
    ) -> GSDEvent:
        """Log plan generation."""
        return self.log(EventType.PLAN_GENERATED, {
            "plan_file": plan_file,
            "task_count": task_count,
            "summary": summary[:500] if summary else None,
            **(metadata or {})
        })
    
    def log_plan_verified(self, passed: bool, issues: list = None, scores: dict = None) -> GSDEvent:
        """Log plan verification result."""
        return self.log(EventType.PLAN_VERIFIED, {
            "passed": passed,
            "issues": issues or [],
            "scores": scores or {}
        })
    
    def log_plan_revision(self, reason: str, iteration: int = 1) -> GSDEvent:
        """Log plan revision request."""
        return self.log(EventType.PLAN_REVISION_REQUESTED, {
            "reason": reason,
            "iteration": iteration
        })
    
    # =========================================================================
    # Convenience Methods - Phases
    # =========================================================================
    
    def log_phase_start(self, phase_number: str, phase_name: str, goals: list = None) -> GSDEvent:
        """Log phase start."""
        self.update_context(phase=phase_name, phase_number=phase_number)
        self.start_timer(f"phase:{phase_number}")
        
        return self.log(EventType.PHASE_STARTED, {
            "phase_number": phase_number,
            "phase_name": phase_name,
            "goals": goals or []
        })
    
    def log_phase_complete(self, phase_number: str, tasks_completed: int, tasks_total: int) -> GSDEvent:
        """Log phase completion."""
        duration = self.stop_timer(f"phase:{phase_number}")
        
        return self.log(EventType.PHASE_COMPLETED, {
            "phase_number": phase_number,
            "tasks_completed": tasks_completed,
            "tasks_total": tasks_total,
            "success_rate": tasks_completed / tasks_total if tasks_total > 0 else 0
        }, duration_ms=duration)
    
    # =========================================================================
    # Convenience Methods - Context & Errors
    # =========================================================================
    
    def log_context_loaded(self, files: list, total_tokens: int = None) -> GSDEvent:
        """Log context files loaded."""
        return self.log(EventType.CONTEXT_LOADED, {
            "files_loaded": files,
            "file_count": len(files),
            "total_tokens": total_tokens
        })
    
    def log_context_warning(self, usage_percent: float, action_taken: str = None) -> GSDEvent:
        """Log context window warning."""
        return self.log(EventType.CONTEXT_WARNING, {
            "usage_percent": usage_percent,
            "action_taken": action_taken
        })
    
    def log_error(self, error_type: str, message: str, recoverable: bool = True, details: dict = None) -> GSDEvent:
        """Log an error."""
        return self.log(EventType.ERROR_OCCURRED, {
            "error_type": error_type,
            "message": message,
            "recoverable": recoverable,
            **(details or {})
        })
    
    def log_error_recovered(self, error_type: str, recovery_action: str) -> GSDEvent:
        """Log error recovery."""
        return self.log(EventType.ERROR_RECOVERED, {
            "error_type": error_type,
            "recovery_action": recovery_action
        })
    
    # =========================================================================
    # Convenience Methods - Tools
    # =========================================================================
    
    def log_tool_pre(self, tool_name: str, tool_input: dict, gsd_command: str = None) -> GSDEvent:
        """Log pre-tool-use event."""
        return self.log(EventType.TOOL_PRE_USE, {
            "tool_name": tool_name,
            "tool_input": tool_input,
            "gsd_command_detected": gsd_command
        })
    
    def log_tool_post(
        self, 
        tool_name: str, 
        exit_code: int, 
        duration_ms: int = None,
        output_length: int = None
    ) -> GSDEvent:
        """Log post-tool-use event."""
        return self.log(EventType.TOOL_POST_USE, {
            "tool_name": tool_name,
            "exit_code": exit_code,
            "output_length": output_length
        }, duration_ms=duration_ms)
    
    # =========================================================================
    # Utility Methods
    # =========================================================================
    
    def _get_gsd_version(self) -> str:
        """Get GSD version if available."""
        try:
            pkg_file = Path(".gsd/package.json")
            if pkg_file.exists():
                with open(pkg_file) as f:
                    return json.load(f).get("version", "unknown")
        except:
            pass
        return "unknown"
    
    def _get_python_version(self) -> str:
        """Get Python version."""
        import sys
        return f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"


# =============================================================================
# Global Logger Instance
# =============================================================================

_logger: Optional[GSDLogger] = None
_logger_lock = threading.Lock()


def get_logger(log_dir: Path = None, debug: bool = None) -> GSDLogger:
    """
    Get or create the global GSD logger.
    
    Thread-safe singleton pattern.
    """
    global _logger
    
    with _logger_lock:
        if _logger is None:
            _logger = GSDLogger(log_dir=log_dir, debug=debug)
        return _logger


def reset_logger():
    """Reset the global logger (mainly for testing)."""
    global _logger
    with _logger_lock:
        _logger = None


# =============================================================================
# CLI Interface
# =============================================================================

if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="GSD Logger CLI")
    parser.add_argument("--test", action="store_true", help="Run a test log sequence")
    parser.add_argument("--debug", action="store_true", help="Enable debug output")
    
    args = parser.parse_args()
    
    if args.test:
        logger = get_logger(debug=args.debug or True)
        
        print("Testing GSD Logger...")
        
        # Simulate a workflow
        logger.log_session_start({"test": True})
        
        evt = logger.log_command_start("/gsd:plan-phase", {"phase": "2.0"})
        print(f"Command event ID: {evt.event_id}")
        
        logger.log_agent_spawn("gsd-researcher", "Research authentication patterns")
        logger.log_agent_complete("gsd-researcher", {"findings": 3})
        
        logger.log_plan_generated("PLAN.md", task_count=5, summary="Authentication phase plan")
        logger.log_plan_verified(passed=True, scores={"completeness": 0.9})
        
        logger.log_task_start("task_001", "Create login endpoint")
        logger.log_task_complete("task_001", verification_passed=True, verification_output="200 OK")
        
        logger.log_command_complete("/gsd:plan-phase")
        logger.log_session_end({"commands": 1, "tasks": 1})
        
        print(f"\nLogs written to: {logger.log_dir}")
        print(f"Session ID: {logger.session_id}")
