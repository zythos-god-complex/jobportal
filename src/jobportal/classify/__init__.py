"""Job description classification: rules first (rules.py), AI second (ai.py)."""
from jobportal.classify.excerpt import build_excerpt, excerpt_hash
from jobportal.classify.rules import extract_facts

__all__ = ["build_excerpt", "excerpt_hash", "extract_facts"]
