#!/usr/bin/env python3
"""
Android Resource Analyzer — Test Runner

Usage:
    python run_tests.py              # Run all tests
    python run_tests.py -v           # Verbose output
    python run_tests.py phase1       # Run only Phase 1 tests
    python run_tests.py edge         # Run only edge case tests
"""

import os
import sys
import unittest
import time

# Ensure imports work
sys.path.insert(0, os.path.dirname(__file__))

from utils.helpers import use_utf8_output  # noqa: E402

# Available test modules
TEST_MODULES = {
    "phase1": "tests.test_phase1_collection",
    "phase2": "tests.test_phase2_references",
    "phase3": "tests.test_phase3_classes",
    "phase4": "tests.test_phase4_usage",
    "phase5": "tests.test_phase5_api",
    "phase6": "tests.test_phase6_deletion",
    "edge": "tests.test_edge_cases",
    "viewbinding": "tests.test_viewbinding",
    "databinding": "tests.test_databinding",
    "false_unused": "tests.test_false_unused",
    "script": "tests.test_script",
}


def main():
    use_utf8_output()
    # Parse args
    verbosity = 2 if "-v" in sys.argv else 1
    filter_args = [a for a in sys.argv[1:] if not a.startswith("-")]

    # Select modules to run
    if filter_args:
        modules = []
        for arg in filter_args:
            if arg in TEST_MODULES:
                modules.append(TEST_MODULES[arg])
            else:
                print(f"Unknown test module: {arg}")
                print(f"Available: {', '.join(TEST_MODULES.keys())}")
                sys.exit(1)
    else:
        modules = list(TEST_MODULES.values())

    # Build test suite
    loader = unittest.TestLoader()
    suite = unittest.TestSuite()

    for module_name in modules:
        try:
            suite.addTests(loader.loadTestsFromName(module_name))
        except Exception as e:
            print(f"Error loading {module_name}: {e}")
            sys.exit(1)

    # Run
    print(f"\n{'='*60}")
    print(f"Android Resource Analyzer — Test Suite")
    print(f"Running {suite.countTestCases()} tests from {len(modules)} modules")
    print(f"{'='*60}\n")

    start = time.time()
    runner = unittest.TextTestRunner(verbosity=verbosity)
    result = runner.run(suite)
    elapsed = time.time() - start

    # Summary
    print(f"\n{'='*60}")
    print(f"Results: {result.testsRun} tests in {elapsed:.2f}s")
    failed_setups = suite.countTestCases() - result.testsRun
    print(f"  ✅ Passed:  {result.testsRun - len(result.failures) - len(result.errors) - len(result.skipped)}")
    if failed_setups:
        print(f"  ⚠️  Not run: {failed_setups}")
    if result.failures:
        print(f"  ❌ Failed:  {len(result.failures)}")
    if result.errors:
        print(f"  💥 Errors:  {len(result.errors)}")
    if result.skipped:
        print(f"  ⏭️  Skipped: {len(result.skipped)}")
    print(f"{'='*60}")

    sys.exit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
