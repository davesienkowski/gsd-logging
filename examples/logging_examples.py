#!/usr/bin/env python3
"""
GSD Logging Examples

Author: David Sienkowski
GitHub: https://github.com/davesienkowski

Demonstrates how to use the GSD logging system programmatically.
"""

import sys
import os
import time

# Add hooks directory to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'hooks'))

from gsd_logger import get_logger, EventType, GSDContext


def example_basic_logging():
    """Basic logging example."""
    print("\n" + "=" * 60)
    print("Example 1: Basic Logging")
    print("=" * 60)
    
    logger = get_logger(debug=True)
    
    # Log session start
    logger.log_session_start({"example": "basic_logging"})
    
    # Log a command
    logger.log_command_start('/gsd:quick', {'task': 'Create hello world'})
    
    # Log task execution
    logger.log_task_start('task_001', 'Create hello.py file')
    time.sleep(0.1)  # Simulate work
    logger.log_task_complete('task_001', verification_passed=True, 
                             verification_output='File created successfully')
    
    # Log command completion
    logger.log_command_complete('/gsd:quick')
    
    # Log session end
    logger.log_session_end({'tasks': 1, 'success': True})
    
    print(f"\nLogs written to: {logger.log_dir}")


def example_agent_workflow():
    """Example showing agent spawning and completion."""
    print("\n" + "=" * 60)
    print("Example 2: Agent Workflow")
    print("=" * 60)
    
    logger = get_logger(debug=True)
    
    # Start a planning command
    logger.log_command_start('/gsd:plan-phase', {'phase': '2.0'})
    
    # Spawn researcher agent
    logger.log_agent_spawn('gsd-researcher', 'Research authentication best practices')
    time.sleep(0.1)
    logger.log(EventType.RESEARCH_COMPLETED, {
        'findings': ['JWT tokens', 'OAuth2', 'Session management'],
        'sources': 3
    })
    logger.log_agent_complete('gsd-researcher', {'findings_count': 3})
    
    # Spawn planner agent
    logger.log_agent_spawn('gsd-planner', 'Create execution plan')
    time.sleep(0.1)
    logger.log_plan_generated('PLAN.md', task_count=5, 
                              summary='Authentication implementation plan')
    logger.log_agent_complete('gsd-planner', {'tasks_created': 5})
    
    # Spawn plan checker
    logger.log_agent_spawn('gsd-plan-checker', 'Verify plan quality')
    time.sleep(0.1)
    logger.log_plan_verified(passed=True, scores={
        'completeness': 0.95,
        'achievability': 0.90,
        'ordering': 1.0
    })
    logger.log_agent_complete('gsd-plan-checker', {'passed': True})
    
    logger.log_command_complete('/gsd:plan-phase')


def example_error_handling():
    """Example showing error logging and recovery."""
    print("\n" + "=" * 60)
    print("Example 3: Error Handling")
    print("=" * 60)
    
    logger = get_logger(debug=True)
    
    logger.log_command_start('/gsd:execute-phase', {'phase': '2.0'})
    
    # Task that fails
    logger.log_task_start('task_001', 'Install dependencies')
    time.sleep(0.1)
    logger.log_error('dependency_error', 'Package not found: flask-xyz', 
                     recoverable=True, details={'package': 'flask-xyz'})
    logger.log_task_failed('task_001', 'Dependency installation failed')
    
    # Recovery attempt
    logger.log_error_recovered('dependency_error', 'Used alternative package')
    
    # Retry task
    logger.log_task_start('task_001', 'Install dependencies (retry)')
    time.sleep(0.1)
    logger.log_task_complete('task_001', verification_passed=True)
    
    logger.log_command_complete('/gsd:execute-phase')


def example_context_management():
    """Example showing context tracking."""
    print("\n" + "=" * 60)
    print("Example 4: Context Management")
    print("=" * 60)
    
    logger = get_logger(debug=True)
    
    # Update context as we progress
    logger.update_context(
        project='todo-api',
        milestone='1.0.0',
        mode='yolo'
    )
    
    logger.log_command_start('/gsd:execute-phase', {'phase': '1.0'})
    
    # Log context loading
    logger.log_context_loaded(
        files=['ROADMAP.md', 'REQUIREMENTS.md', 'CONTEXT.md'],
        total_tokens=15000
    )
    
    # Simulate context growing
    logger.log_context_warning(usage_percent=75.0, action_taken=None)
    
    # More work...
    logger.log_task_start('task_001', 'Create database models')
    logger.log_task_complete('task_001', verification_passed=True)
    
    # Context getting full
    logger.log_context_warning(usage_percent=90.0, action_taken='compacting')
    logger.log(EventType.CONTEXT_COMPACTED, {
        'before_tokens': 180000,
        'after_tokens': 120000,
        'reduction_percent': 33.3
    })
    
    logger.log_command_complete('/gsd:execute-phase')


def example_phase_workflow():
    """Example showing full phase workflow."""
    print("\n" + "=" * 60)
    print("Example 5: Full Phase Workflow")
    print("=" * 60)
    
    logger = get_logger(debug=True)
    
    # Update context
    logger.update_context(project='dashboard', milestone='1.0.0')
    
    # Start milestone
    logger.log(EventType.MILESTONE_STARTED, {
        'version': '1.0.0',
        'description': 'Initial release'
    })
    
    # Phase 1
    logger.log_phase_start('1.0', 'Setup', goals=['Project structure', 'Dependencies'])
    
    tasks = [
        ('task_101', 'Initialize project'),
        ('task_102', 'Install dependencies'),
        ('task_103', 'Configure linting'),
    ]
    
    for task_id, task_name in tasks:
        logger.log_task_start(task_id, task_name)
        time.sleep(0.05)
        logger.log_task_complete(task_id, verification_passed=True)
    
    logger.log_phase_complete('1.0', tasks_completed=3, tasks_total=3)
    
    # Phase 2
    logger.log_phase_start('2.0', 'Core Features', goals=['API endpoints', 'Database'])
    
    tasks = [
        ('task_201', 'Create user model'),
        ('task_202', 'Create API endpoints'),
        ('task_203', 'Add authentication'),
    ]
    
    completed = 0
    for task_id, task_name in tasks:
        logger.log_task_start(task_id, task_name)
        time.sleep(0.05)
        # Simulate one failure
        if task_id == 'task_202':
            logger.log_error('test_failure', 'API test failed', recoverable=True)
            logger.log_task_complete(task_id, verification_passed=False,
                                    verification_output='Test failed: 404 error')
        else:
            logger.log_task_complete(task_id, verification_passed=True)
            completed += 1
    
    logger.log_phase_complete('2.0', tasks_completed=completed, tasks_total=3)
    
    # Complete milestone
    logger.log(EventType.MILESTONE_COMPLETED, {
        'version': '1.0.0',
        'phases_completed': 2,
        'total_tasks': 6,
        'passed_tasks': 5
    })


def example_custom_events():
    """Example showing custom event logging."""
    print("\n" + "=" * 60)
    print("Example 6: Custom Events")
    print("=" * 60)
    
    logger = get_logger(debug=True)
    
    # Log file events
    logger.log(EventType.FILE_CREATED, {
        'path': 'src/models/user.py',
        'size_bytes': 1234,
        'language': 'python'
    })
    
    # Log user interaction
    logger.log(EventType.USER_INPUT_REQUESTED, {
        'question': 'Should I proceed with database migration?',
        'options': ['yes', 'no', 'skip']
    })
    
    logger.log(EventType.USER_INPUT_RECEIVED, {
        'response': 'yes',
        'response_time_ms': 5000
    })
    
    # Log checkpoint
    logger.log(EventType.CHECKPOINT_CREATED, {
        'checkpoint_id': 'cp_001',
        'phase': '2.0',
        'task': 'task_203',
        'state_size_kb': 45
    })


def main():
    """Run all examples."""
    print("\n" + "🚀 GSD Logging Examples")
    print("=" * 60)
    
    examples = [
        ("Basic Logging", example_basic_logging),
        ("Agent Workflow", example_agent_workflow),
        ("Error Handling", example_error_handling),
        ("Context Management", example_context_management),
        ("Phase Workflow", example_phase_workflow),
        ("Custom Events", example_custom_events),
    ]
    
    for name, func in examples:
        try:
            func()
            print(f"\n✅ {name} - Complete")
        except Exception as e:
            print(f"\n❌ {name} - Failed: {e}")
    
    print("\n" + "=" * 60)
    print("All examples complete!")
    print("\nTo view the logs:")
    print("  python tools/query_logs.py --stats")
    print("  python tools/query_logs.py --timeline")
    print("=" * 60)


if __name__ == "__main__":
    main()
