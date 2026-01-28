#!/usr/bin/env python3
"""
GSD Logging Setup Script

Author: David Sienkowski
GitHub: https://github.com/davesienkowski

Installs GSD logging infrastructure into a project.

Usage:
    python setup_logging.py                    # Install to current directory
    python setup_logging.py --path /my/project # Install to specific path
    python setup_logging.py --global           # Install globally to ~/.gsd
"""

import os
import sys
import shutil
import argparse
import json
from pathlib import Path


# Files to install
HOOK_FILES = [
    "hooks/gsd_logger.py",
    "hooks/pre_tool_use.py",
    "hooks/post_tool_use.py",
    "hooks/subagent_stop.py",
    "hooks/session_start.py",
    "hooks/session_end.py",
]

TOOL_FILES = [
    "tools/query_logs.py",
    "tools/visualize_workflow.py",
    "tools/benchmark_from_logs.py",
]

CONFIG_FILES = [
    "config/logging_config.yaml",
]


def get_script_dir() -> Path:
    """Get the directory containing this script."""
    return Path(__file__).parent.resolve()


def install_files(source_dir: Path, target_dir: Path, files: list, verbose: bool = True):
    """Copy files from source to target directory."""
    for file_path in files:
        src = source_dir / file_path
        dst = target_dir / file_path
        
        if not src.exists():
            print(f"  ⚠️  Source file not found: {src}")
            continue
        
        # Create parent directories
        dst.parent.mkdir(parents=True, exist_ok=True)
        
        # Copy file
        shutil.copy2(src, dst)
        
        # Make executable if it's a Python script
        if dst.suffix == ".py":
            dst.chmod(dst.stat().st_mode | 0o111)
        
        if verbose:
            print(f"  ✓ Installed: {file_path}")


def setup_claude_settings(target_dir: Path, merge: bool = True):
    """Set up Claude Code settings with hooks."""
    settings_file = target_dir / ".claude" / "settings.json"
    
    # Our hook configuration
    hook_config = {
        "hooks": {
            "SessionStart": [{
                "hooks": [{
                    "type": "command",
                    "command": f"python3 {target_dir}/.gsd/hooks/session_start.py"
                }]
            }],
            "SessionEnd": [{
                "hooks": [{
                    "type": "command",
                    "command": f"python3 {target_dir}/.gsd/hooks/session_end.py"
                }]
            }],
            "PreToolUse": [{
                "matcher": "",
                "hooks": [{
                    "type": "command",
                    "command": f"python3 {target_dir}/.gsd/hooks/pre_tool_use.py"
                }]
            }],
            "PostToolUse": [{
                "matcher": "",
                "hooks": [{
                    "type": "command",
                    "command": f"python3 {target_dir}/.gsd/hooks/post_tool_use.py"
                }]
            }],
            "SubagentStop": [{
                "hooks": [{
                    "type": "command",
                    "command": f"python3 {target_dir}/.gsd/hooks/subagent_stop.py"
                }]
            }],
            "Stop": [{
                "hooks": [{
                    "type": "command",
                    "command": f"python3 {target_dir}/.gsd/hooks/session_end.py"
                }]
            }]
        }
    }
    
    # Create .claude directory
    settings_file.parent.mkdir(parents=True, exist_ok=True)
    
    # Load existing settings if present and merge requested
    existing = {}
    if settings_file.exists() and merge:
        try:
            with open(settings_file) as f:
                existing = json.load(f)
        except json.JSONDecodeError:
            pass
    
    # Merge hook configs
    if merge and "hooks" in existing:
        for hook_type, hooks in hook_config["hooks"].items():
            if hook_type in existing["hooks"]:
                # Append our hooks to existing
                existing["hooks"][hook_type].extend(hooks)
            else:
                existing["hooks"][hook_type] = hooks
        hook_config = existing
    elif merge:
        hook_config = {**existing, **hook_config}
    
    # Write settings
    with open(settings_file, 'w') as f:
        json.dump(hook_config, f, indent=2)
    
    print(f"  ✓ Configured: .claude/settings.json")


def create_directories(target_dir: Path):
    """Create required directories."""
    dirs = [
        target_dir / ".gsd" / "hooks",
        target_dir / ".gsd" / "tools",
        target_dir / ".gsd" / "config",
        target_dir / ".gsd" / "logs" / "sessions",
        target_dir / ".gsd" / "logs" / "workflows",
        target_dir / ".gsd" / "state",
    ]
    
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)


def create_gitignore(target_dir: Path):
    """Create/update .gitignore for logs."""
    gitignore = target_dir / ".gsd" / ".gitignore"
    
    content = """# GSD Logging - Ignore log files
logs/
state/
*.jsonl

# Keep config
!config/
"""
    
    with open(gitignore, 'w') as f:
        f.write(content)
    
    print(f"  ✓ Created: .gsd/.gitignore")


def main():
    parser = argparse.ArgumentParser(
        description="Install GSD logging infrastructure",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s                         Install to current directory
  %(prog)s --path /path/to/project Install to specific path
  %(prog)s --global                Install to ~/.gsd (global)
  %(prog)s --no-claude-settings    Don't modify Claude settings
        """
    )
    
    parser.add_argument("--path", "-p", help="Target directory (default: current)")
    parser.add_argument("--global", "-g", dest="global_install", action="store_true",
                       help="Install globally to ~/.gsd")
    parser.add_argument("--no-claude-settings", action="store_true",
                       help="Don't modify Claude Code settings")
    parser.add_argument("--no-merge", action="store_true",
                       help="Replace Claude settings instead of merging")
    parser.add_argument("--verbose", "-v", action="store_true",
                       help="Verbose output")
    
    args = parser.parse_args()
    
    # Determine source and target directories
    source_dir = get_script_dir()
    
    if args.global_install:
        target_dir = Path.home() / ".gsd"
    elif args.path:
        target_dir = Path(args.path).resolve()
    else:
        target_dir = Path.cwd()
    
    print(f"\n🚀 Installing GSD Logging")
    print(f"   Source: {source_dir}")
    print(f"   Target: {target_dir}")
    print()
    
    # Create directories
    print("📁 Creating directories...")
    create_directories(target_dir)
    
    # Install hook files
    print("\n📝 Installing hook files...")
    gsd_dir = target_dir / ".gsd"
    install_files(source_dir, gsd_dir, HOOK_FILES, args.verbose)
    
    # Install tool files
    print("\n🔧 Installing tool files...")
    install_files(source_dir, gsd_dir, TOOL_FILES, args.verbose)
    
    # Install config files
    print("\n⚙️  Installing config files...")
    install_files(source_dir, gsd_dir, CONFIG_FILES, args.verbose)
    
    # Create .gitignore
    print("\n📋 Creating .gitignore...")
    create_gitignore(target_dir)
    
    # Set up Claude settings
    if not args.no_claude_settings:
        print("\n🔗 Configuring Claude Code hooks...")
        setup_claude_settings(target_dir, merge=not args.no_merge)
    
    print("\n✅ Installation complete!")
    print()
    print("Next steps:")
    print(f"  1. Start Claude Code in {target_dir}")
    print("  2. Run any GSD command (e.g., /gsd:help)")
    print("  3. Check logs with: python .gsd/tools/query_logs.py --stats")
    print()
    
    if args.global_install:
        print("Note: For global installation, you may need to update your")
        print("Claude Code settings to point to the global hooks location.")
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
