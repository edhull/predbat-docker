"""Replace application startup only while testing the real container entrypoint."""

print("PREDBAT_TEST_STARTUP: simulated application failure", flush=True)
# A deliberate nonzero exit lets the test observe the wrapper restarting Python.
raise SystemExit(42)
