import os
import sys

# Add this package's directory to sys.path so that
# `tools` and `services` are importable when ADK loads
# the agent from a parent directory.
sys.path.insert(0, os.path.dirname(__file__))
