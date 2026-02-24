#!/usr/bin/env python3
"""
BDH-Claude Wrapper - Entry Point

A simple script to run the BDH-enhanced Claude system.
"""

import sys
import os

# Add the parent directory to path so 'claude_bdh_wrapper' can be imported
script_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(script_dir)
sys.path.insert(0, parent_dir)

from claude_bdh_wrapper.cli.main import main

if __name__ == "__main__":
    main()
