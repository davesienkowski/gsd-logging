#!/usr/bin/env python3
"""
GSD Workflow Visualization Tool

Author: David Sienkowski
GitHub: https://github.com/davesienkowski

Generates Mermaid diagrams and other visualizations from GSD logs.

Usage:
    python visualize_workflow.py --session sess_abc123
    python visualize_workflow.py --session sess_abc123 --format mermaid
    python visualize_workflow.py --session sess_abc123 --output workflow.md
"""

import json
import argparse
import sys
from pathlib import Path
from datetime import datetime
from collections import defaultdict
from typing import Optional


def load_events(log_file: Path) -> list[dict]:
    """Load events from JSONL file."""
    events = []
    
    if not log_file.exists():
        print(f"Error: Log file not found: {log_file}", file=sys.stderr)
        return events
    
    with open(log_file) as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    
    return events


def generate_mermaid_flowchart(events: list[dict]) -> str:
    """
    Generate a Mermaid flowchart from events.
    
    Shows the flow of commands, agents, and tasks.
    """
    lines = ["flowchart TD"]
    
    nodes = {}
    edges = []
    subgraphs = defaultdict(list)
    
    # Process events to build graph
    for event in events:
        event_id = event.get("event_id", "")[:8]
        parent_id = event.get("parent_event_id", "")[:8] if event.get("parent_event_id") else None
        event_type = event.get("event_type", "").replace("gsd.", "")
        payload = event.get("payload", {})
        context = event.get("gsd_context", {})
        
        # Skip tool events for cleaner visualization
        if "tool" in event_type:
            continue
        
        # Determine label
        label = event_type.split(".")[-1]
        if "command" in payload:
            label = payload["command"].replace("/gsd:", "")
        elif "agent" in payload:
            label = payload["agent"].replace("gsd-", "")
        elif "task_name" in payload:
            label = payload["task_name"][:25]
        elif "phase_number" in payload:
            label = f"Phase {payload['phase_number']}"
        
        # Clean label for Mermaid
        label = label.replace('"', "'").replace("\n", " ")
        
        # Determine node shape and style based on event type
        shape_start, shape_end = "[", "]"
        style_class = ""
        
        if "error" in event_type or "failed" in event_type:
            shape_start, shape_end = "{{", "}}"
            style_class = ":::error"
        elif "completed" in event_type or "passed" in event_type:
            shape_start, shape_end = "([", "])"
            style_class = ":::success"
        elif "started" in event_type or "invoked" in event_type:
            shape_start, shape_end = "([", "])"
            style_class = ":::start"
        elif "spawned" in event_type:
            shape_start, shape_end = "[[", "]]"
            style_class = ":::agent"
        elif "plan" in event_type:
            shape_start, shape_end = "[/", "/]"
            style_class = ":::plan"
        
        # Create node
        node_def = f'{event_id}{shape_start}"{label}"{shape_end}{style_class}'
        nodes[event_id] = node_def
        
        # Create edge if has parent
        if parent_id and parent_id in nodes:
            edge_label = ""
            if "completed" in event_type:
                edge_label = "|done|"
            elif "failed" in event_type:
                edge_label = "|failed|"
            edges.append(f"{parent_id} -->{edge_label} {event_id}")
        
        # Group by phase if available
        if context.get("phase"):
            subgraphs[context["phase"]].append(event_id)
    
    # Build output
    # Add subgraphs for phases
    for phase, node_ids in subgraphs.items():
        if len(node_ids) > 1:
            lines.append(f"    subgraph {phase.replace(' ', '_')}")
            for nid in node_ids:
                if nid in nodes:
                    lines.append(f"        {nodes[nid]}")
            lines.append("    end")
    
    # Add remaining nodes
    nodes_in_subgraph = set()
    for node_ids in subgraphs.values():
        nodes_in_subgraph.update(node_ids)
    
    for nid, node_def in nodes.items():
        if nid not in nodes_in_subgraph:
            lines.append(f"    {node_def}")
    
    # Add edges
    for edge in edges:
        lines.append(f"    {edge}")
    
    # Add styles
    lines.extend([
        "",
        "    classDef error fill:#f96,stroke:#333,color:#000",
        "    classDef success fill:#9f6,stroke:#333,color:#000",
        "    classDef start fill:#69f,stroke:#333,color:#fff",
        "    classDef agent fill:#f9f,stroke:#333,color:#000",
        "    classDef plan fill:#ff9,stroke:#333,color:#000",
    ])
    
    return "\n".join(lines)


def generate_mermaid_sequence(events: list[dict]) -> str:
    """
    Generate a Mermaid sequence diagram from events.
    
    Shows the interaction between orchestrator and agents over time.
    """
    lines = ["sequenceDiagram"]
    
    # Define participants
    participants = {"User": True, "Orchestrator": True}
    
    # Find all agents
    for event in events:
        payload = event.get("payload", {})
        if "agent" in payload:
            agent = payload["agent"].replace("gsd-", "").title()
            participants[agent] = True
    
    # Add participants
    for p in participants:
        lines.append(f"    participant {p}")
    
    lines.append("")
    
    # Process events
    current_agent = "Orchestrator"
    
    for event in events:
        event_type = event.get("event_type", "").replace("gsd.", "")
        payload = event.get("payload", {})
        
        # Skip noise events
        if "tool" in event_type:
            continue
        
        # Command invoked
        if event_type == "command.invoked":
            cmd = payload.get("command", "command").replace("/gsd:", "")
            lines.append(f"    User->>Orchestrator: {cmd}")
        
        # Agent spawned
        elif event_type == "agent.spawned":
            agent = payload.get("agent", "agent").replace("gsd-", "").title()
            task = payload.get("task", "task")[:30]
            lines.append(f"    Orchestrator->>+{agent}: {task}")
            current_agent = agent
        
        # Agent completed
        elif event_type == "agent.completed":
            agent = payload.get("agent", "agent").replace("gsd-", "").title()
            lines.append(f"    {agent}-->>-Orchestrator: done")
            current_agent = "Orchestrator"
        
        # Plan generated
        elif event_type == "plan.generated":
            task_count = payload.get("task_count", "?")
            lines.append(f"    Note over {current_agent}: Plan: {task_count} tasks")
        
        # Plan verified
        elif event_type == "plan.verified":
            passed = "✓" if payload.get("passed") else "✗"
            lines.append(f"    Note over {current_agent}: Verified {passed}")
        
        # Phase started
        elif event_type == "phase.started":
            phase = payload.get("phase_number", "?")
            lines.append(f"    Note over Orchestrator: Phase {phase} started")
        
        # Task completed
        elif event_type == "task.completed":
            passed = "✓" if payload.get("verification_passed") else "✗"
            task_id = payload.get("task_id", "task")
            lines.append(f"    Note right of {current_agent}: {task_id} {passed}")
        
        # Error
        elif "error" in event_type:
            msg = payload.get("message", "error")[:20]
            lines.append(f"    Note over {current_agent}: ⚠️ {msg}")
        
        # Command completed
        elif event_type == "command.completed":
            lines.append(f"    Orchestrator-->>User: done")
    
    return "\n".join(lines)


def generate_mermaid_gantt(events: list[dict]) -> str:
    """
    Generate a Mermaid Gantt chart from events.
    
    Shows timing of phases, tasks, and agents.
    """
    lines = [
        "gantt",
        "    title GSD Workflow Timeline",
        "    dateFormat HH:mm:ss",
        "    axisFormat %H:%M",
        ""
    ]
    
    # Group events by phase
    sections = defaultdict(list)
    
    start_times = {}
    end_times = {}
    
    for event in events:
        event_id = event.get("event_id", "")
        event_type = event.get("event_type", "").replace("gsd.", "")
        payload = event.get("payload", {})
        context = event.get("gsd_context", {})
        ts = event.get("timestamp", "")
        
        # Determine section
        section = context.get("phase", "Main")
        
        # Track start/end times
        if "started" in event_type or "invoked" in event_type or "spawned" in event_type:
            # Determine item name
            if "command" in payload:
                name = payload["command"].replace("/gsd:", "")
            elif "agent" in payload:
                name = payload["agent"]
            elif "task_name" in payload:
                name = payload["task_name"][:20]
            elif "phase_number" in payload:
                name = f"Phase {payload['phase_number']}"
            else:
                continue
            
            start_times[name] = ts
            sections[section].append(name)
        
        elif "completed" in event_type or "failed" in event_type:
            if "command" in payload:
                name = payload["command"].replace("/gsd:", "")
            elif "agent" in payload:
                name = payload["agent"]
            elif "task_id" in payload:
                # Try to find task name
                name = payload.get("task_id", "task")
            elif "phase_number" in payload:
                name = f"Phase {payload['phase_number']}"
            else:
                continue
            
            end_times[name] = ts
    
    # Build Gantt entries
    for section, items in sections.items():
        lines.append(f"    section {section}")
        
        for item in items:
            start = start_times.get(item, "")
            end = end_times.get(item, "")
            
            if start and end:
                # Parse times
                try:
                    start_dt = datetime.fromisoformat(start.replace('Z', '+00:00'))
                    end_dt = datetime.fromisoformat(end.replace('Z', '+00:00'))
                    
                    start_str = start_dt.strftime("%H:%M:%S")
                    duration = (end_dt - start_dt).total_seconds()
                    
                    # Determine status
                    status = ""
                    if "error" in item.lower():
                        status = "crit, "
                    elif "active" in item.lower():
                        status = "active, "
                    
                    lines.append(f"    {item} :{status}{start_str}, {int(duration)}s")
                except (ValueError, TypeError):
                    pass
    
    return "\n".join(lines)


def generate_ascii_tree(events: list[dict]) -> str:
    """
    Generate ASCII tree representation of event hierarchy.
    """
    lines = []
    
    # Build parent-child relationships
    children = defaultdict(list)
    roots = []
    event_map = {}
    
    for event in events:
        event_id = event.get("event_id", "")
        parent_id = event.get("parent_event_id")
        event_map[event_id] = event
        
        if parent_id:
            children[parent_id].append(event_id)
        else:
            roots.append(event_id)
    
    def format_event(event: dict) -> str:
        event_type = event.get("event_type", "").replace("gsd.", "")
        payload = event.get("payload", {})
        
        # Determine label
        if "command" in payload:
            return f"{event_type}: {payload['command']}"
        elif "agent" in payload:
            return f"{event_type}: {payload['agent']}"
        elif "task_name" in payload:
            return f"{event_type}: {payload['task_name'][:30]}"
        else:
            return event_type
    
    def print_tree(event_id: str, prefix: str = "", is_last: bool = True):
        if event_id not in event_map:
            return
        
        event = event_map[event_id]
        
        # Determine connector
        connector = "└── " if is_last else "├── "
        
        # Determine icon
        event_type = event.get("event_type", "")
        icon = "📋"
        if "error" in event_type:
            icon = "❌"
        elif "completed" in event_type:
            icon = "✅"
        elif "started" in event_type:
            icon = "▶️"
        elif "spawned" in event_type:
            icon = "🤖"
        elif "plan" in event_type:
            icon = "📝"
        
        lines.append(f"{prefix}{connector}{icon} {format_event(event)}")
        
        # Print children
        child_ids = children.get(event_id, [])
        for i, child_id in enumerate(child_ids):
            child_prefix = prefix + ("    " if is_last else "│   ")
            print_tree(child_id, child_prefix, i == len(child_ids) - 1)
    
    lines.append("GSD Workflow Tree")
    lines.append("=" * 50)
    
    for i, root_id in enumerate(roots):
        print_tree(root_id, "", i == len(roots) - 1)
    
    return "\n".join(lines)


def generate_summary(events: list[dict]) -> str:
    """Generate a text summary of the workflow."""
    lines = []
    
    # Count events
    event_counts = defaultdict(int)
    commands = []
    agents = []
    tasks = {"total": 0, "passed": 0, "failed": 0}
    errors = []
    
    for event in events:
        event_type = event.get("event_type", "").replace("gsd.", "")
        payload = event.get("payload", {})
        
        event_counts[event_type] += 1
        
        if event_type == "command.invoked":
            commands.append(payload.get("command", "unknown"))
        
        if event_type == "agent.spawned":
            agents.append(payload.get("agent", "unknown"))
        
        if event_type == "task.completed":
            tasks["total"] += 1
            if payload.get("verification_passed"):
                tasks["passed"] += 1
            else:
                tasks["failed"] += 1
        
        if "error" in event_type:
            errors.append(payload.get("message", "unknown error"))
    
    lines.append("=" * 60)
    lines.append("                    WORKFLOW SUMMARY")
    lines.append("=" * 60)
    lines.append("")
    lines.append(f"Total Events: {len(events)}")
    lines.append("")
    
    if commands:
        lines.append("Commands Executed:")
        for cmd in commands:
            lines.append(f"  • {cmd}")
        lines.append("")
    
    if agents:
        lines.append("Agents Spawned:")
        agent_counts = defaultdict(int)
        for a in agents:
            agent_counts[a] += 1
        for agent, count in sorted(agent_counts.items()):
            lines.append(f"  • {agent}: {count}x")
        lines.append("")
    
    if tasks["total"] > 0:
        lines.append("Tasks:")
        lines.append(f"  • Total: {tasks['total']}")
        lines.append(f"  • Passed: {tasks['passed']}")
        lines.append(f"  • Failed: {tasks['failed']}")
        success_rate = tasks['passed'] / tasks['total'] * 100
        lines.append(f"  • Success Rate: {success_rate:.1f}%")
        lines.append("")
    
    if errors:
        lines.append(f"Errors ({len(errors)}):")
        for err in errors[:5]:
            lines.append(f"  ⚠️ {err[:60]}...")
        if len(errors) > 5:
            lines.append(f"  ... and {len(errors) - 5} more")
        lines.append("")
    
    lines.append("=" * 60)
    
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Generate visualizations from GSD logs",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Formats:
  flowchart  - Mermaid flowchart showing event relationships
  sequence   - Mermaid sequence diagram showing agent interactions
  gantt      - Mermaid Gantt chart showing timing
  tree       - ASCII tree of event hierarchy
  summary    - Text summary of workflow

Examples:
  %(prog)s --session sess_abc123
  %(prog)s --session sess_abc123 --format sequence
  %(prog)s --session sess_abc123 --output workflow.md
  %(prog)s --file custom.jsonl --format gantt
        """
    )
    
    # Input options
    parser.add_argument("--session", "-s", help="Session ID to visualize")
    parser.add_argument("--workflow", "-w", help="Workflow ID to visualize")
    parser.add_argument("--file", "-f", help="Log file path")
    parser.add_argument("--log-dir", default=".gsd/logs", help="Log directory")
    
    # Output options
    parser.add_argument("--format", "-F", 
                       choices=["flowchart", "sequence", "gantt", "tree", "summary", "all"],
                       default="flowchart",
                       help="Output format (default: flowchart)")
    parser.add_argument("--output", "-o", help="Output file (default: stdout)")
    parser.add_argument("--wrap-markdown", action="store_true",
                       help="Wrap Mermaid in markdown code blocks")
    
    args = parser.parse_args()
    
    log_dir = Path(args.log_dir)
    
    # Determine log file
    if args.file:
        log_file = Path(args.file)
    elif args.session:
        log_file = log_dir / "sessions" / f"{args.session}.jsonl"
    elif args.workflow:
        log_file = log_dir / "workflows" / f"{args.workflow}.jsonl"
    else:
        log_file = log_dir / "events.jsonl"
    
    # Load events
    events = load_events(log_file)
    
    if not events:
        print("No events found.", file=sys.stderr)
        return 1
    
    print(f"Loaded {len(events)} events from {log_file}", file=sys.stderr)
    
    # Generate visualization
    outputs = []
    
    formats = [args.format] if args.format != "all" else ["flowchart", "sequence", "tree", "summary"]
    
    for fmt in formats:
        if fmt == "flowchart":
            output = generate_mermaid_flowchart(events)
        elif fmt == "sequence":
            output = generate_mermaid_sequence(events)
        elif fmt == "gantt":
            output = generate_mermaid_gantt(events)
        elif fmt == "tree":
            output = generate_ascii_tree(events)
        elif fmt == "summary":
            output = generate_summary(events)
        else:
            output = ""
        
        # Wrap in markdown if requested
        if args.wrap_markdown and fmt in ("flowchart", "sequence", "gantt"):
            output = f"```mermaid\n{output}\n```"
        
        outputs.append(output)
    
    result = "\n\n".join(outputs)
    
    # Output
    if args.output:
        with open(args.output, 'w') as f:
            f.write(result)
        print(f"Written to {args.output}", file=sys.stderr)
    else:
        print(result)


if __name__ == "__main__":
    main()
