#!/usr/bin/env python3
"""Run edge-case WhatsApp messages and print a pass/fail report (uses live Ollama if AGENT_MODE=primary)."""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_agent_edge_live.db")

import importlib.util

_spec = importlib.util.spec_from_file_location(
    "agent_edge",
    os.path.join(ROOT, "tests", "test_agent_edge_messages.py"),
)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
CASES = _mod.CASES
chat = _mod.chat
chat_thread = _mod.chat_thread


def main():
    passed = 0
    failed = 0
    print("Agent edge message suite\n" + "=" * 60)
    for label, spec, check in CASES:
        try:
            if isinstance(spec, list):
                replies = chat_thread(spec)
                ok = check(replies)
                reply = replies[-1]["reply"]
                msg = " -> ".join(spec)
            else:
                body = chat(spec)
                ok = check(body)
                reply = body["reply"]
                msg = spec
            status = "PASS" if ok else "FAIL"
            if ok:
                passed += 1
            else:
                failed += 1
            print(f"\n[{status}] {label}")
            print(f"  In:  {msg[:120]}")
            print(f"  Out: {reply[:280].replace(chr(10), ' ')}...")
        except Exception as exc:
            failed += 1
            print(f"\n[ERROR] {label}: {exc}")
    print("\n" + "=" * 60)
    print(f"Passed: {passed}  Failed: {failed}  Total: {len(CASES)}")
    if failed:
        print("\nTip: ensure Ollama is running and AGENT_MODE=primary in .env for best results.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
