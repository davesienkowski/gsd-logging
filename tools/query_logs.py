#!/usr/bin/env python3
"""
GSD Log Query Tool

Author: David Sienkowski
GitHub: https://github.com/davesienkowski

CLI for querying, filtering, and analyzing GSD logs.

Usage:
    python query_logs.py --stats                    # Show statistics
    python query_logs.py --timeline                 # Show event timeline
    python query_logs.py --errors                   # Show errors only
    python query_logs.py --session sess_abc123      # Filter by session
    python query_logs.py --type task                # Filter by event type
    python query_logs.py --export report.json       # Export to JSON
"""

import json
import argparse
import sys
from pathlib import Path
from datetime import datetime, timedelta
from collections import defaultdict
from typing import Optional
import statistics as stats_module


def load_events(log_file: Path) -> list[dict]:
    """Load events from JSONL file."""
    events = []
    
    if not log_file.exists():
        print(f"Error: Log file not found: {log_file}", file=sys.stderr)
        return events
    
    with open(log_file) as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError as e:
                print(f"Warning: Invalid JSON on line {line_num}: {e}", file=sys.stderr)
    
    return events


def filter_events(
    events: list[dict],
    event_type: str = None,
    session_id: str = None,
    workflow_id: str = None,
    since: datetime = None,
    until: datetime = None,
    errors_only: bool = False,
) -> list[dict]:
    """Filter events by various criteria."""
    filtered = events
    
    if event_type:
        filtered = [e for e in filtered if event_type.lower() in e.get("event_type", "").lower()]
    
    if session_id:
        filtered = [e for e in filtered if e.get("session_id") == session_id]
    
    if workflow_id:
        filtered = [e for e in filtered if e.get("workflow_id") == workflow_id]
    
    if since:
        filtered = [e for e in filtered if _parse_timestamp(e.get("timestamp")) >= since]
    
    if until:
        filtered = [e for e in filtered if _parse_timestamp(e.get("timestamp")) <= until]
    
    if errors_only:
        filtered = [e for e in filtered if "error" in e.get("event_type", "").lower()]
    
    return filtered


def _parse_timestamp(ts: str) -> Optional[datetime]:
    """Parse ISO timestamp string."""
    if not ts:
        return None
    try:
        # Handle both 'Z' and '+00:00' formats
        ts = ts.replace('Z', '+00:00')
        return datetime.fromisoformat(ts)
    except ValueError:
        return None


def calculate_stats(events: list[dict]) -> dict:
    """Calculate comprehensive statistics from events."""
    stats = {
        "total_events": len(events),
        "event_types": defaultdict(int),
        "sessions": set(),
        "workflows": set(),
        
        # Commands
        "commands": defaultdict(lambda: {"invoked": 0, "completed": 0, "failed": 0}),
        
        # Tasks
        "tasks": {"started": 0, "completed": 0, "failed": 0, "passed": 0},
        
        # Agents
        "agents": defaultdict(lambda: {"spawned": 0, "completed": 0, "errored": 0}),
        
        # Timing
        "durations_ms": [],
        
        # Errors
        "errors": [],
        "error_types": defaultdict(int),
    }
    
    for event in events:
        event_type = event.get("event_type", "unknown")
        payload = event.get("payload", {})
        
        # Basic counts
        stats["event_types"][event_type] += 1
        
        if event.get("session_id"):
            stats["sessions"].add(event["session_id"])
        
        if event.get("workflow_id"):
            stats["workflows"].add(event["workflow_id"])
        
        # Timing
        duration = event.get("duration_ms") or payload.get("duration_ms")
        if duration:
            stats["durations_ms"].append(duration)
        
        # Commands
        if "command" in event_type:
            cmd = payload.get("command", "unknown")
            if "invoked" in event_type:
                stats["commands"][cmd]["invoked"] += 1
            elif "completed" in event_type:
                stats["commands"][cmd]["completed"] += 1
            elif "failed" in event_type:
                stats["commands"][cmd]["failed"] += 1
        
        # Tasks
        if event_type == "gsd.task.started":
            stats["tasks"]["started"] += 1
        elif event_type == "gsd.task.completed":
            stats["tasks"]["completed"] += 1
            if payload.get("verification_passed"):
                stats["tasks"]["passed"] += 1
        elif event_type == "gsd.task.failed":
            stats["tasks"]["failed"] += 1
        
        # Agents
        if "agent" in event_type:
            agent = payload.get("agent", "unknown")
            if "spawned" in event_type:
                stats["agents"][agent]["spawned"] += 1
            elif "completed" in event_type:
                stats["agents"][agent]["completed"] += 1
            elif "error" in event_type:
                stats["agents"][agent]["errored"] += 1
        
        # Errors
        if "error" in event_type.lower():
            stats["errors"].append({
                "timestamp": event.get("timestamp"),
                "type": payload.get("error_type", "unknown"),
                "message": payload.get("message", "")[:200],
                "session": event.get("session_id"),
            })
            stats["error_types"][payload.get("error_type", "unknown")] += 1
    
    # Convert sets to counts
    stats["session_count"] = len(stats["sessions"])
    stats["workflow_count"] = len(stats["workflows"])
    stats["sessions"] = list(stats["sessions"])
    stats["workflows"] = list(stats["workflows"])
    
    # Convert defaultdicts
    stats["event_types"] = dict(stats["event_types"])
    stats["commands"] = dict(stats["commands"])
    stats["agents"] = dict(stats["agents"])
    stats["error_types"] = dict(stats["error_types"])
    
    # Calculate timing stats
    if stats["durations_ms"]:
        stats["timing"] = {
            "total_ms": sum(stats["durations_ms"]),
            "avg_ms": stats_module.mean(stats["durations_ms"]),
            "median_ms": stats_module.median(stats["durations_ms"]),
            "min_ms": min(stats["durations_ms"]),
            "max_ms": max(stats["durations_ms"]),
        }
    
    # Calculate success rates
    total_tasks = stats["tasks"]["completed"] + stats["tasks"]["failed"]
    stats["task_success_rate"] = stats["tasks"]["passed"] / total_tasks if total_tasks > 0 else None
    
    return stats


def print_stats(stats: dict):
    """Print formatted statistics."""
    print("\n" + "=" * 70)
    print("                        GSD LOG STATISTICS")
    print("=" * 70)
    
    print(f"\n📊 Overview")
    print(f"   Total Events:    {stats['total_events']:,}")
    print(f"   Sessions:        {stats['session_count']}")
    print(f"   Workflows:       {stats['workflow_count']}")
    
    print(f"\n📋 Event Types")
    for event_type, count in sorted(stats['event_types'].items(), key=lambda x: -x[1])[:15]:
        short_type = event_type.replace("gsd.", "")
        print(f"   {short_type:<40} {count:>6}")
    if len(stats['event_types']) > 15:
        print(f"   ... and {len(stats['event_types']) - 15} more types")
    
    print(f"\n🎯 Commands")
    for cmd, counts in sorted(stats['commands'].items(), key=lambda x: -x[1]['invoked']):
        success_rate = counts['completed'] / counts['invoked'] * 100 if counts['invoked'] > 0 else 0
        print(f"   {cmd:<35} {counts['invoked']:>4} invoked, {success_rate:>5.1f}% success")
    
    print(f"\n✅ Tasks")
    print(f"   Started:     {stats['tasks']['started']}")
    print(f"   Completed:   {stats['tasks']['completed']}")
    print(f"   Failed:      {stats['tasks']['failed']}")
    print(f"   Passed:      {stats['tasks']['passed']}")
    if stats['task_success_rate'] is not None:
        print(f"   Success Rate: {stats['task_success_rate']*100:.1f}%")
    
    if stats['agents']:
        print(f"\n🤖 Agents")
        for agent, counts in sorted(stats['agents'].items(), key=lambda x: -x[1]['spawned']):
            print(f"   {agent:<35} {counts['spawned']:>4} spawned, {counts['completed']:>4} completed, {counts['errored']:>4} errors")
    
    if stats.get('timing'):
        print(f"\n⏱️  Timing")
        timing = stats['timing']
        print(f"   Total:   {timing['total_ms']/1000:.1f}s")
        print(f"   Average: {timing['avg_ms']:.0f}ms")
        print(f"   Median:  {timing['median_ms']:.0f}ms")
        print(f"   Range:   {timing['min_ms']:.0f}ms - {timing['max_ms']:.0f}ms")
    
    if stats['errors']:
        print(f"\n❌ Errors ({len(stats['errors'])})")
        for err_type, count in sorted(stats['error_types'].items(), key=lambda x: -x[1]):
            print(f"   {err_type:<35} {count:>4}")
        
        print(f"\n   Recent errors:")
        for err in stats['errors'][-5:]:
            ts = err['timestamp'][:19] if err['timestamp'] else "N/A"
            print(f"   [{ts}] {err['type']}: {err['message'][:50]}...")
    
    print("\n" + "=" * 70)


def print_timeline(events: list[dict], limit: int = 50, verbose: bool = False):
    """Print event timeline."""
    print("\n" + "=" * 70)
    print("                         EVENT TIMELINE")
    print("=" * 70 + "\n")
    
    # Event type icons
    icons = {
        "session.start": "🟢",
        "session.end": "🔴",
        "command.invoked": "📝",
        "command.completed": "✅",
        "command.failed": "❌",
        "task.started": "▶️ ",
        "task.completed": "✔️ ",
        "task.failed": "✖️ ",
        "agent.spawned": "🤖",
        "agent.completed": "🏁",
        "agent.error": "💥",
        "plan.generated": "📋",
        "plan.verified": "✓ ",
        "phase.started": "🚀",
        "phase.completed": "🎯",
        "error.occurred": "⚠️ ",
        "error.recovered": "🔧",
        "tool.pre_use": "🔧",
        "tool.post_use": "🔨",
    }
    
    displayed = events[-limit:] if len(events) > limit else events
    
    for event in displayed:
        ts = event.get("timestamp", "")[:19]
        event_type = event.get("event_type", "unknown").replace("gsd.", "")
        payload = event.get("payload", {})
        
        # Find matching icon
        icon = "📋"
        for key, emoji in icons.items():
            if key in event_type:
                icon = emoji
                break
        
        # Build description
        desc_parts = []
        if "command" in payload:
            desc_parts.append(payload["command"])
        if "agent" in payload:
            desc_parts.append(f"agent={payload['agent']}")
        if "task_name" in payload:
            desc_parts.append(payload["task_name"][:40])
        if "task_id" in payload:
            desc_parts.append(f"[{payload['task_id']}]")
        if "error" in payload:
            desc_parts.append(f"error: {payload['error'][:30]}...")
        if "message" in payload and "error" in event_type:
            desc_parts.append(payload["message"][:40])
        
        desc = " | ".join(desc_parts) if desc_parts else ""
        
        # Print event
        print(f"{ts} {icon} {event_type:<30} {desc}")
        
        # Verbose mode: show full payload
        if verbose and payload:
            for key, value in payload.items():
                if key not in ("command", "agent", "task_name", "task_id", "error", "message"):
                    val_str = str(value)[:60]
                    print(f"{'':>20} └─ {key}: {val_str}")
    
    if len(events) > limit:
        print(f"\n... showing last {limit} of {len(events)} events")
    
    print()


def print_errors(events: list[dict]):
    """Print error details."""
    error_events = [e for e in events if "error" in e.get("event_type", "").lower()]
    
    print("\n" + "=" * 70)
    print(f"                      ERRORS ({len(error_events)} total)")
    print("=" * 70 + "\n")
    
    if not error_events:
        print("No errors found! 🎉\n")
        return
    
    for event in error_events:
        ts = event.get("timestamp", "")[:19]
        event_type = event.get("event_type", "").replace("gsd.", "")
        payload = event.get("payload", {})
        context = event.get("gsd_context", {})
        
        print(f"❌ [{ts}] {event_type}")
        print(f"   Session:  {event.get('session_id', 'N/A')}")
        
        if context:
            if context.get("command"):
                print(f"   Command:  {context['command']}")
            if context.get("phase"):
                print(f"   Phase:    {context['phase']}")
            if context.get("agent"):
                print(f"   Agent:    {context['agent']}")
        
        print(f"   Type:     {payload.get('error_type', 'unknown')}")
        print(f"   Message:  {payload.get('message', 'No message')}")
        
        if payload.get("recoverable") is not None:
            print(f"   Recoverable: {'Yes' if payload['recoverable'] else 'No'}")
        
        print()


def export_report(events: list[dict], output_path: str, stats: dict):
    """Export comprehensive report to JSON."""
    report = {
        "generated_at": datetime.now().isoformat(),
        "summary": {
            "total_events": stats["total_events"],
            "sessions": stats["session_count"],
            "workflows": stats["workflow_count"],
            "task_success_rate": stats.get("task_success_rate"),
            "error_count": len(stats.get("errors", [])),
        },
        "statistics": stats,
        "events": events,
    }
    
    with open(output_path, 'w') as f:
        json.dump(report, f, indent=2, default=str)
    
    print(f"Report exported to: {output_path}")


def list_sessions(log_dir: Path):
    """List all available sessions."""
    sessions_dir = log_dir / "sessions"
    
    if not sessions_dir.exists():
        print("No sessions found.")
        return
    
    print("\n" + "=" * 70)
    print("                       AVAILABLE SESSIONS")
    print("=" * 70 + "\n")
    
    sessions = []
    for meta_file in sessions_dir.glob("*.meta.json"):
        try:
            with open(meta_file) as f:
                meta = json.load(f)
                sessions.append(meta)
        except (json.JSONDecodeError, OSError):
            pass
    
    # Sort by start time
    sessions.sort(key=lambda x: x.get("started_at", ""), reverse=True)
    
    for sess in sessions[:20]:
        session_id = sess.get("session_id", "unknown")
        started = sess.get("started_at", "")[:19]
        ended = sess.get("ended_at", "")[:19] if sess.get("ended_at") else "running"
        stats = sess.get("stats", {})
        
        print(f"📁 {session_id}")
        print(f"   Started:  {started}")
        print(f"   Ended:    {ended}")
        if stats:
            print(f"   Events:   {stats.get('total_events', 'N/A')}")
            print(f"   Commands: {stats.get('commands_invoked', 'N/A')}")
        print()
    
    if len(sessions) > 20:
        print(f"... and {len(sessions) - 20} more sessions")


def main():
    parser = argparse.ArgumentParser(
        description="Query and analyze GSD logs",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --stats                    Show statistics for all events
  %(prog)s --timeline                 Show event timeline
  %(prog)s --errors                   Show errors only
  %(prog)s --session sess_abc123      Filter by session
  %(prog)s --type task                Filter by event type containing 'task'
  %(prog)s --since 1h                 Events from last hour
  %(prog)s --list-sessions            List all sessions
  %(prog)s --export report.json       Export full report
        """
    )
    
    # Filter options
    parser.add_argument("--session", "-s", help="Filter by session ID")
    parser.add_argument("--workflow", "-w", help="Filter by workflow ID")
    parser.add_argument("--type", "-t", help="Filter by event type (substring match)")
    parser.add_argument("--since", help="Events since (e.g., '1h', '30m', '2d')")
    parser.add_argument("--until", help="Events until (ISO format)")
    
    # Display options
    parser.add_argument("--stats", action="store_true", help="Show statistics")
    parser.add_argument("--timeline", action="store_true", help="Show event timeline")
    parser.add_argument("--errors", action="store_true", help="Show errors only")
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose output")
    parser.add_argument("--limit", "-n", type=int, default=50, help="Limit timeline events")
    
    # Session management
    parser.add_argument("--list-sessions", action="store_true", help="List all sessions")
    
    # Export
    parser.add_argument("--export", help="Export report to JSON file")
    
    # Input
    parser.add_argument("--file", "-f", default=".gsd/logs/events.jsonl", 
                       help="Log file path (default: .gsd/logs/events.jsonl)")
    parser.add_argument("--log-dir", default=".gsd/logs", help="Log directory")
    
    args = parser.parse_args()
    
    log_dir = Path(args.log_dir)
    
    # Handle --list-sessions
    if args.list_sessions:
        list_sessions(log_dir)
        return
    
    # Determine log file
    if args.session:
        log_file = log_dir / "sessions" / f"{args.session}.jsonl"
    elif args.workflow:
        log_file = log_dir / "workflows" / f"{args.workflow}.jsonl"
    else:
        log_file = Path(args.file)
    
    # Load events
    events = load_events(log_file)
    
    if not events:
        print("No events found.")
        return
    
    # Parse --since
    since = None
    if args.since:
        now = datetime.now()
        if args.since.endswith('h'):
            hours = int(args.since[:-1])
            since = now - timedelta(hours=hours)
        elif args.since.endswith('m'):
            minutes = int(args.since[:-1])
            since = now - timedelta(minutes=minutes)
        elif args.since.endswith('d'):
            days = int(args.since[:-1])
            since = now - timedelta(days=days)
    
    # Parse --until
    until = None
    if args.until:
        until = datetime.fromisoformat(args.until)
    
    # Filter events
    events = filter_events(
        events,
        event_type=args.type,
        session_id=args.session,
        workflow_id=args.workflow,
        since=since,
        until=until,
        errors_only=args.errors and not args.stats,
    )
    
    print(f"Loaded {len(events)} events from {log_file}")
    
    # Calculate stats (needed for multiple outputs)
    event_stats = calculate_stats(events)
    
    # Output
    if args.stats:
        print_stats(event_stats)
    
    if args.timeline:
        print_timeline(events, limit=args.limit, verbose=args.verbose)
    
    if args.errors and not args.stats:
        print_errors(events)
    
    if args.export:
        export_report(events, args.export, event_stats)
    
    # Default: show stats if no specific output requested
    if not any([args.stats, args.timeline, args.errors, args.export]):
        print_stats(event_stats)


if __name__ == "__main__":
    main()
