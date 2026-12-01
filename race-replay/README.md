# Deterministic concurrency race replay

This local Python experiment reproduces a lost counter update through two concurrent HTTP requests. Named gates inside the server prescribe the interleaving, making the failure repeatable across runs.

## Run

Use Python 3.10 or newer on macOS or Linux. The experiment uses only the standard library and requires permission to bind a loopback socket. From the repository root run:

```sh
python3 race-replay/replay.py --output race-replay/results.json
python3 -m unittest discover -s race-replay -v
```

No installation, credentials, external services, or environment variables are required. The server binds an available port on `127.0.0.1` and shuts down after each run. Results are printed as JSON and optionally saved with `--output`. The output file is ignored by Git.

## Schedule and mechanism

`schedule.json` is the replay input. It contains `A.read`, `B.read`, `A.write`, and `B.write` exactly once, with each request's read preceding its write. Pass a different file with `--schedule path.json`.

Two request handlers increment an initially zero counter. The default schedule makes both handlers read zero before either writes. The baseline writes each handler's saved value plus one, finishing at one. The atomic variant acquires a shared lock around the current-value increment, finishing at two under the same schedule. Its earlier read remains in the trace for comparison but does not determine the committed value.

The controller waits for each gate to be reached, releases it, and waits for its operation to complete before releasing the next gate. Gates have bounded waits. A timeout fails the run and releases waiting handlers during cleanup.

## Reading measured results

The JSON report includes the supplied schedule, baseline and atomic event sequences, initial and final counters, HTTP response statuses, and the `invariant_preserved` result. A local run with the saved schedule observed baseline `final_counter=1` and atomic `final_counter=2`. The tests repeat the lost-update schedule and verify all six valid interleavings for the atomic variant, along with a serial baseline and malformed-schedule rejection.

This is a synthetic fixture deliberately instrumented with server-side gates. It demonstrates execution-order control and the lost-update mechanism. Network arrival timing and external-server behavior are outside the measured results. Last-byte synchronization can bring arrivals closer together, while this fixture directly controls when reads and writes execute.

## Development and recovery

Edit `replay.py` and run the test command above. If loopback binding is denied, grant the terminal or test runner local socket access and rerun. If a gate times out, inspect the schedule and traceback. Replaying starts a fresh in-memory counter and a new server, so failed runs leave no persistent counter state. The same commands apply on a Mac and a Linux host. This experiment has no deployment step.
