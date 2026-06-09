"""calibrate — agentic Harbor/Terminal-Bench family calibration harness.

Deterministic mechanics (discover, run, parse, gate, classify, count, align,
report) wrap an LLM-in-the-loop editor that rewrites instructions and authors
verifier test cases, looping each family toward its target score bands while
preserving oracle=1.0 / nop=0.0 and easy>medium>hard.

See README.md and ``python -m calibrate --help``.
"""

__version__ = "0.1.0"
