#!/usr/bin/env python3
"""
GSD Benchmark Extraction Tool

Author: David Sienkowski
GitHub: https://github.com/davesienkowski

Extracts benchmark-relevant metrics from GSD logs for evaluation.
Connects logging to the benchmarking framework.

Usage:
    python benchmark_from_logs.py --session sess_abc123
    python benchmark_from_logs.py --compare sess_gsd,sess_baseline
    python benchmark_from_logs.py --output metrics.json
"""

import json
import argparse
import sys
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass, asdict, field
from typing import Optional
import statistics as stats_module


@dataclass
class BenchmarkRun:
    """Metrics extracted from a single GSD session."""
    session_id: str
    timestamp: str = ""
    
    # Task metrics
    tasks_started: int = 0
    tasks_completed: int = 0
    tasks_failed: int = 0
    tasks_verification_passed: int = 0
    task_completion_rate: float = 0.0
    task_success_rate: float = 0.0
    
    # Command metrics
    commands_invoked: int = 0
    commands_completed: int = 0
    commands_failed: int = 0
    command_success_rate: float = 0.0
    
    # Agent metrics
    agents_spawned: int = 0
    agents_completed: int = 0
    agents_errored: int = 0
    agent_success_rate: float = 0.0
    
    # Planning metrics
    plans_generated: int = 0
    plans_verified: int = 0
    plans_passed: int = 0
    plan_verification_rate: float = 0.0
    total_plan_tasks: int = 0
    
    # Phase metrics
    phases_started: int = 0
    phases_completed: int = 0
    phase_completion_rate: float = 0.0
    
    # Error metrics
    errors_occurred: int = 0
    errors_recovered: int = 0
    error_rate: float = 0.0
    context_warnings: int = 0
    
    # Timing metrics
    total_duration_ms: int = 0
    avg_task_duration_ms: float = 0.0
    avg_agent_duration_ms: float = 0.0
    
    # Resource metrics
    total_tokens: int = 0
    total_tool_calls: int = 0
    
    # Derived metrics
    efficiency_score: float = 0.0  # tasks_completed / (tokens / 1000)
    reliability_score: float = 0.0  # weighted combination of success rates


@dataclass
class BenchmarkComparison:
    """Comparison between two benchmark runs (GSD vs baseline)."""
    gsd_run: BenchmarkRun
    baseline_run: BenchmarkRun
    
    # Improvement metrics (positive = GSD better)
    task_completion_improvement: float = 0.0
    task_success_improvement: float = 0.0
    command_success_improvement: float = 0.0
    error_rate_reduction: float = 0.0
    efficiency_improvement: float = 0.0
    
    # Cost metrics
    token_overhead: float = 0.0  # (gsd_tokens - baseline_tokens) / baseline_tokens
    time_overhead: float = 0.0  # (gsd_time - baseline_time) / baseline_time
    
    # Overall assessment
    net_benefit: float = 0.0  # Quality improvement - cost overhead
    recommendation: str = ""


def load_events(log_file: Path) -> list[dict]:
    """Load events from JSONL file."""
    events = []
    
    if not log_file.exists():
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


def extract_benchmark_metrics(session_id: str, log_dir: Path = None) -> BenchmarkRun:
    """
    Extract benchmark-relevant metrics from a session's logs.
    
    Args:
        session_id: The session ID to extract metrics from
        log_dir: Log directory path (default: .gsd/logs)
        
    Returns:
        BenchmarkRun with populated metrics
    """
    log_dir = log_dir or Path(".gsd/logs")
    log_file = log_dir / "sessions" / f"{session_id}.jsonl"
    
    events = load_events(log_file)
    
    run = BenchmarkRun(session_id=session_id)
    
    if not events:
        return run
    
    # Get timestamp from first event
    if events:
        run.timestamp = events[0].get("timestamp", "")
    
    # Timing tracking
    task_durations = []
    agent_durations = []
    
    for event in events:
        event_type = event.get("event_type", "")
        payload = event.get("payload", {})
        duration = event.get("duration_ms") or payload.get("duration_ms")
        
        # Task metrics
        if event_type == "gsd.task.started":
            run.tasks_started += 1
        elif event_type == "gsd.task.completed":
            run.tasks_completed += 1
            if payload.get("verification_passed"):
                run.tasks_verification_passed += 1
            if duration:
                task_durations.append(duration)
        elif event_type == "gsd.task.failed":
            run.tasks_failed += 1
        
        # Command metrics
        elif event_type == "gsd.command.invoked":
            run.commands_invoked += 1
        elif event_type == "gsd.command.completed":
            run.commands_completed += 1
        elif event_type == "gsd.command.failed":
            run.commands_failed += 1
        
        # Agent metrics
        elif event_type == "gsd.agent.spawned":
            run.agents_spawned += 1
        elif event_type == "gsd.agent.completed":
            run.agents_completed += 1
            if duration:
                agent_durations.append(duration)
        elif event_type == "gsd.agent.error":
            run.agents_errored += 1
        
        # Planning metrics
        elif event_type == "gsd.plan.generated":
            run.plans_generated += 1
            run.total_plan_tasks += payload.get("task_count", 0)
        elif event_type == "gsd.plan.verified":
            run.plans_verified += 1
            if payload.get("passed"):
                run.plans_passed += 1
        
        # Phase metrics
        elif event_type == "gsd.phase.started":
            run.phases_started += 1
        elif event_type == "gsd.phase.completed":
            run.phases_completed += 1
        
        # Error metrics
        elif event_type == "gsd.error.occurred":
            run.errors_occurred += 1
        elif event_type == "gsd.error.recovered":
            run.errors_recovered += 1
        elif event_type == "gsd.context.warning":
            run.context_warnings += 1
        
        # Tool metrics
        elif event_type == "gsd.tool.pre_use":
            run.total_tool_calls += 1
        
        # Token tracking
        if "tokens_used" in payload:
            run.total_tokens += payload["tokens_used"]
        
        # Duration tracking
        if duration:
            run.total_duration_ms += duration
    
    # Calculate rates
    total_tasks = run.tasks_completed + run.tasks_failed
    if total_tasks > 0:
        run.task_completion_rate = run.tasks_completed / run.tasks_started if run.tasks_started > 0 else 0
        run.task_success_rate = run.tasks_verification_passed / total_tasks
    
    total_commands = run.commands_completed + run.commands_failed
    if total_commands > 0:
        run.command_success_rate = run.commands_completed / total_commands
    
    total_agents = run.agents_completed + run.agents_errored
    if total_agents > 0:
        run.agent_success_rate = run.agents_completed / total_agents
    
    if run.plans_verified > 0:
        run.plan_verification_rate = run.plans_passed / run.plans_verified
    
    if run.phases_started > 0:
        run.phase_completion_rate = run.phases_completed / run.phases_started
    
    total_events = len(events)
    if total_events > 0:
        run.error_rate = run.errors_occurred / total_events
    
    # Calculate timing averages
    if task_durations:
        run.avg_task_duration_ms = stats_module.mean(task_durations)
    
    if agent_durations:
        run.avg_agent_duration_ms = stats_module.mean(agent_durations)
    
    # Calculate derived metrics
    if run.total_tokens > 0:
        run.efficiency_score = run.tasks_completed / (run.total_tokens / 1000)
    
    # Reliability score: weighted combination of success rates
    run.reliability_score = (
        0.4 * run.task_success_rate +
        0.3 * run.command_success_rate +
        0.2 * run.agent_success_rate +
        0.1 * (1 - run.error_rate)
    )
    
    return run


def compare_runs(gsd_run: BenchmarkRun, baseline_run: BenchmarkRun) -> BenchmarkComparison:
    """
    Compare GSD run against baseline to measure improvement.
    
    Args:
        gsd_run: Metrics from GSD-enhanced run
        baseline_run: Metrics from baseline (no GSD) run
        
    Returns:
        BenchmarkComparison with improvement metrics
    """
    comparison = BenchmarkComparison(
        gsd_run=gsd_run,
        baseline_run=baseline_run
    )
    
    # Calculate improvements (positive = GSD better)
    if baseline_run.task_completion_rate > 0:
        comparison.task_completion_improvement = (
            (gsd_run.task_completion_rate - baseline_run.task_completion_rate) /
            baseline_run.task_completion_rate * 100
        )
    
    if baseline_run.task_success_rate > 0:
        comparison.task_success_improvement = (
            (gsd_run.task_success_rate - baseline_run.task_success_rate) /
            baseline_run.task_success_rate * 100
        )
    
    if baseline_run.command_success_rate > 0:
        comparison.command_success_improvement = (
            (gsd_run.command_success_rate - baseline_run.command_success_rate) /
            baseline_run.command_success_rate * 100
        )
    
    # Error rate reduction (positive = fewer errors with GSD)
    if baseline_run.error_rate > 0:
        comparison.error_rate_reduction = (
            (baseline_run.error_rate - gsd_run.error_rate) /
            baseline_run.error_rate * 100
        )
    
    # Efficiency improvement
    if baseline_run.efficiency_score > 0:
        comparison.efficiency_improvement = (
            (gsd_run.efficiency_score - baseline_run.efficiency_score) /
            baseline_run.efficiency_score * 100
        )
    
    # Cost metrics
    if baseline_run.total_tokens > 0:
        comparison.token_overhead = (
            (gsd_run.total_tokens - baseline_run.total_tokens) /
            baseline_run.total_tokens * 100
        )
    
    if baseline_run.total_duration_ms > 0:
        comparison.time_overhead = (
            (gsd_run.total_duration_ms - baseline_run.total_duration_ms) /
            baseline_run.total_duration_ms * 100
        )
    
    # Net benefit: quality improvement minus cost overhead
    quality_improvement = (
        comparison.task_success_improvement * 0.5 +
        comparison.error_rate_reduction * 0.3 +
        comparison.efficiency_improvement * 0.2
    )
    
    cost_overhead = (
        comparison.token_overhead * 0.6 +
        comparison.time_overhead * 0.4
    )
    
    comparison.net_benefit = quality_improvement - (cost_overhead * 0.5)
    
    # Generate recommendation
    if comparison.net_benefit > 10:
        comparison.recommendation = "STRONG: GSD provides significant benefit"
    elif comparison.net_benefit > 0:
        comparison.recommendation = "POSITIVE: GSD provides modest benefit"
    elif comparison.net_benefit > -10:
        comparison.recommendation = "NEUTRAL: GSD overhead roughly equals benefit"
    else:
        comparison.recommendation = "NEGATIVE: GSD overhead exceeds benefit"
    
    return comparison


def print_metrics(run: BenchmarkRun, title: str = "Benchmark Metrics"):
    """Print metrics in formatted table."""
    print("\n" + "=" * 60)
    print(f"  {title}")
    print("=" * 60)
    print(f"  Session: {run.session_id}")
    print(f"  Time:    {run.timestamp[:19] if run.timestamp else 'N/A'}")
    print()
    
    print("  TASK METRICS")
    print(f"    Started:     {run.tasks_started:>6}")
    print(f"    Completed:   {run.tasks_completed:>6}")
    print(f"    Failed:      {run.tasks_failed:>6}")
    print(f"    Passed:      {run.tasks_verification_passed:>6}")
    print(f"    Completion:  {run.task_completion_rate*100:>5.1f}%")
    print(f"    Success:     {run.task_success_rate*100:>5.1f}%")
    print()
    
    print("  COMMAND METRICS")
    print(f"    Invoked:     {run.commands_invoked:>6}")
    print(f"    Completed:   {run.commands_completed:>6}")
    print(f"    Failed:      {run.commands_failed:>6}")
    print(f"    Success:     {run.command_success_rate*100:>5.1f}%")
    print()
    
    print("  AGENT METRICS")
    print(f"    Spawned:     {run.agents_spawned:>6}")
    print(f"    Completed:   {run.agents_completed:>6}")
    print(f"    Errored:     {run.agents_errored:>6}")
    print(f"    Success:     {run.agent_success_rate*100:>5.1f}%")
    print()
    
    print("  PLANNING METRICS")
    print(f"    Plans:       {run.plans_generated:>6}")
    print(f"    Verified:    {run.plans_verified:>6}")
    print(f"    Passed:      {run.plans_passed:>6}")
    print(f"    Pass Rate:   {run.plan_verification_rate*100:>5.1f}%")
    print()
    
    print("  ERROR METRICS")
    print(f"    Errors:      {run.errors_occurred:>6}")
    print(f"    Recovered:   {run.errors_recovered:>6}")
    print(f"    Warnings:    {run.context_warnings:>6}")
    print(f"    Error Rate:  {run.error_rate*100:>5.2f}%")
    print()
    
    print("  RESOURCE METRICS")
    print(f"    Duration:    {run.total_duration_ms/1000:>6.1f}s")
    print(f"    Avg Task:    {run.avg_task_duration_ms:>6.0f}ms")
    print(f"    Tokens:      {run.total_tokens:>6}")
    print(f"    Tool Calls:  {run.total_tool_calls:>6}")
    print()
    
    print("  DERIVED METRICS")
    print(f"    Efficiency:  {run.efficiency_score:>6.2f}")
    print(f"    Reliability: {run.reliability_score*100:>5.1f}%")
    print()
    print("=" * 60)


def print_comparison(comp: BenchmarkComparison):
    """Print comparison results."""
    print("\n" + "=" * 70)
    print("                    BENCHMARK COMPARISON")
    print("=" * 70)
    print(f"  GSD Session:      {comp.gsd_run.session_id}")
    print(f"  Baseline Session: {comp.baseline_run.session_id}")
    print()
    
    print("  METRIC                          GSD      BASELINE    CHANGE")
    print("  " + "-" * 60)
    
    # Task success
    print(f"  Task Success Rate         {comp.gsd_run.task_success_rate*100:>6.1f}%    "
          f"{comp.baseline_run.task_success_rate*100:>6.1f}%    "
          f"{comp.task_success_improvement:>+6.1f}%")
    
    # Command success
    print(f"  Command Success Rate      {comp.gsd_run.command_success_rate*100:>6.1f}%    "
          f"{comp.baseline_run.command_success_rate*100:>6.1f}%    "
          f"{comp.command_success_improvement:>+6.1f}%")
    
    # Error rate
    print(f"  Error Rate                {comp.gsd_run.error_rate*100:>6.2f}%    "
          f"{comp.baseline_run.error_rate*100:>6.2f}%    "
          f"{comp.error_rate_reduction:>+6.1f}%")
    
    # Efficiency
    print(f"  Efficiency Score          {comp.gsd_run.efficiency_score:>6.2f}     "
          f"{comp.baseline_run.efficiency_score:>6.2f}     "
          f"{comp.efficiency_improvement:>+6.1f}%")
    
    print()
    print("  COST METRICS")
    print(f"  Token Overhead:    {comp.token_overhead:>+6.1f}%")
    print(f"  Time Overhead:     {comp.time_overhead:>+6.1f}%")
    print()
    
    print("  OVERALL")
    print(f"  Net Benefit Score: {comp.net_benefit:>+6.1f}")
    print(f"  Recommendation:    {comp.recommendation}")
    print()
    print("=" * 70)


def main():
    parser = argparse.ArgumentParser(
        description="Extract benchmark metrics from GSD logs",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s --session sess_abc123                      # Extract metrics for one session
  %(prog)s --compare sess_gsd,sess_baseline           # Compare GSD vs baseline
  %(prog)s --session sess_abc123 --output metrics.json
  %(prog)s --all --output all_metrics.json            # Extract all sessions
        """
    )
    
    # Input options
    parser.add_argument("--session", "-s", help="Session ID to extract metrics from")
    parser.add_argument("--compare", "-c", 
                       help="Compare two sessions: gsd_session,baseline_session")
    parser.add_argument("--all", action="store_true", help="Extract metrics from all sessions")
    parser.add_argument("--log-dir", default=".gsd/logs", help="Log directory")
    
    # Output options
    parser.add_argument("--output", "-o", help="Output file (JSON)")
    parser.add_argument("--format", "-f", choices=["text", "json", "csv"], default="text",
                       help="Output format (default: text)")
    
    args = parser.parse_args()
    
    log_dir = Path(args.log_dir)
    
    # Handle comparison mode
    if args.compare:
        sessions = args.compare.split(",")
        if len(sessions) != 2:
            print("Error: --compare requires two session IDs separated by comma", 
                  file=sys.stderr)
            return 1
        
        gsd_session, baseline_session = sessions
        
        gsd_run = extract_benchmark_metrics(gsd_session.strip(), log_dir)
        baseline_run = extract_benchmark_metrics(baseline_session.strip(), log_dir)
        
        comparison = compare_runs(gsd_run, baseline_run)
        
        if args.format == "json" or args.output:
            result = {
                "gsd": asdict(gsd_run),
                "baseline": asdict(baseline_run),
                "comparison": {
                    "task_success_improvement": comparison.task_success_improvement,
                    "command_success_improvement": comparison.command_success_improvement,
                    "error_rate_reduction": comparison.error_rate_reduction,
                    "efficiency_improvement": comparison.efficiency_improvement,
                    "token_overhead": comparison.token_overhead,
                    "time_overhead": comparison.time_overhead,
                    "net_benefit": comparison.net_benefit,
                    "recommendation": comparison.recommendation,
                }
            }
            
            if args.output:
                with open(args.output, 'w') as f:
                    json.dump(result, f, indent=2)
                print(f"Written to {args.output}")
            else:
                print(json.dumps(result, indent=2))
        else:
            print_comparison(comparison)
        
        return 0
    
    # Handle single session
    if args.session:
        run = extract_benchmark_metrics(args.session, log_dir)
        
        if args.format == "json" or args.output:
            result = asdict(run)
            if args.output:
                with open(args.output, 'w') as f:
                    json.dump(result, f, indent=2)
                print(f"Written to {args.output}")
            else:
                print(json.dumps(result, indent=2))
        else:
            print_metrics(run)
        
        return 0
    
    # Handle all sessions
    if args.all:
        sessions_dir = log_dir / "sessions"
        
        if not sessions_dir.exists():
            print("No sessions found.", file=sys.stderr)
            return 1
        
        runs = []
        for log_file in sessions_dir.glob("*.jsonl"):
            session_id = log_file.stem
            if session_id.endswith(".meta"):
                continue
            run = extract_benchmark_metrics(session_id, log_dir)
            runs.append(asdict(run))
        
        if args.output:
            with open(args.output, 'w') as f:
                json.dump(runs, f, indent=2)
            print(f"Extracted {len(runs)} sessions to {args.output}")
        else:
            print(json.dumps(runs, indent=2))
        
        return 0
    
    # No input specified
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
