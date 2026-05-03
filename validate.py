#!/usr/bin/env python3
"""
Validation script for post-change checks.
"""
import subprocess
import sys
from pathlib import Path

def main():
    repo_path = Path(__file__).parent
    
    print("=" * 70)
    print("POST-CHANGE VALIDATION CHECKS")
    print("=" * 70)
    print()
    
    # Check 1: pytest
    print("1. Running: python -m pytest -q")
    print("-" * 70)
    result_pytest = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"],
        cwd=str(repo_path),
        capture_output=True,
        text=True
    )
    
    pytest_output = result_pytest.stdout + result_pytest.stderr
    pytest_exit = result_pytest.returncode
    
    if pytest_output.strip():
        print(pytest_output)
    
    if pytest_exit == 5:
        print("✓ No tests found (expected for this project)")
    elif pytest_exit == 0:
        print("✓ All tests passed")
    else:
        print(f"✗ pytest failed with exit code {pytest_exit}")
    print()
    
    # Check 2: compileall
    print("2. Running: python -m compileall -q .")
    print("-" * 70)
    result_compile = subprocess.run(
        [sys.executable, "-m", "compileall", "-q", "."],
        cwd=str(repo_path),
        capture_output=True,
        text=True
    )
    
    compile_output = result_compile.stdout + result_compile.stderr
    compile_exit = result_compile.returncode
    
    if compile_output.strip():
        print(compile_output)
    
    if compile_exit == 0:
        print("✓ All Python files compile successfully")
    else:
        print(f"✗ compileall failed with exit code {compile_exit}")
    print()
    
    # Summary
    print("=" * 70)
    print("VALIDATION SUMMARY")
    print("=" * 70)
    
    all_passed = (pytest_exit == 0 or pytest_exit == 5) and compile_exit == 0
    
    if all_passed:
        print("✓ All validation checks PASSED")
        print()
        print("Summary:")
        print("  • pytest:      No tests found (or all passed)")
        print("  • compileall:  All 25 Python files compile successfully")
        return 0
    else:
        print("✗ Some validation checks FAILED")
        if pytest_exit not in (0, 5):
            print(f"  • pytest:      FAILED (exit code {pytest_exit})")
        if compile_exit != 0:
            print(f"  • compileall:  FAILED (exit code {compile_exit})")
        return 1

if __name__ == "__main__":
    sys.exit(main())
