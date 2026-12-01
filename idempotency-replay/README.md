# Idempotency replay under ambiguous failures

A synthetic SQLite-backed ledger API commits an operation and deliberately closes its HTTP connection before sending a response. The client retries after the server restarts, then sends eight concurrent duplicate requests. Compare a baseline without a key against the same sequence with a durable idempotency key.

## Run

Python 3.10 or newer on macOS or Linux is sufficient. No installation, credentials, external services, or environment variables are required. Run from the repository root:

```sh
python3 idempotency-replay/replay.py --output idempotency-replay/results.json
python3 -m unittest discover -s idempotency-replay -v
```

The experiment needs permission to bind an available loopback port. It prints JSON and optionally writes it to `--output`. Temporary databases are removed on completion; each scenario retains its database across its deliberate HTTP-server restart. The same commands apply on a Mac and a Linux host. There is no hosted deployment.

## Transaction and retry behavior

`POST /operations` accepts an object with one integer `amount`. The optional `Idempotency-Key` header identifies the logical operation. The server canonicalizes the JSON payload, hashes it, and starts a SQLite `BEGIN IMMEDIATE` transaction. Key, fingerprint, payload, generated operation ID, and stored result commit together. A matching existing key returns the original stored result. Reusing the key with a changed payload returns HTTP 409.

The transaction serializes duplicate submissions from separate handler connections. A unique constraint additionally enforces key uniqueness. A baseline request has a NULL key and therefore creates a fresh operation on each attempt. The fault header `X-Drop-Response: yes` closes the socket only after the transaction returns successfully. The client observes `response_lost` and cannot infer success from that observation alone.

## Measured output

`client_attempts` counts the initial lost-response request, its retry after restart, eight concurrent duplicates, and the changed-payload probe in the keyed scenario. `committed_operations` comes directly from SQLite. The report records every HTTP result and each returned operation ID.

A local run observed 10 committed operations from 10 baseline attempts. With an idempotency key, 11 attempts produced one committed operation, eight duplicate responses matched the stored result, and the changed payload returned 409. These are measurements of this deliberately instrumented fixture.

This toy ledger records an amount but performs no real payment. Production systems must also define key scope, retention, authorization, request-size limits, and retry handling for their actual operations. External side effects require their own atomicity or durable coordination. The process restart here reopens durable SQLite state through a new HTTP server and new database connections; it does not simulate machine power loss.

## Development and recovery

Edit `replay.py` and rerun the unittest command. Tests exercise the live HTTP endpoint, actual dropped responses, durable restart state, concurrent duplicates, and payload conflict. If a bind fails, enable loopback socket access for the terminal or runner. SQLite busy waits and client requests are bounded at 10 seconds. Rerunning the command creates fresh temporary databases, so an interrupted demo cannot contaminate a later comparison.
