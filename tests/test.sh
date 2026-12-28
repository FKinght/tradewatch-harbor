#!/usr/bin/env bash
set -euo pipefail

echo "============================================================"
echo "TradeWatch Harbor Verifier"
echo "============================================================"

set +e
python -m pytest -v /app/tests_baseline /tests/test_outputs.py
EXIT_CODE=$?
set -e

echo "============================================================"
if [ "$EXIT_CODE" -eq 0 ]; then
    echo "VERIFIER RESULT: PASS (exit=0)"
else
    echo "VERIFIER RESULT: FAIL (exit=${EXIT_CODE})"
fi
echo "============================================================"
exit "$EXIT_CODE"
