"""Synthetic ledger API demonstrating retries after a committed response is lost."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
from http.client import RemoteDisconnected
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
import sqlite3
import tempfile
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen


class PayloadConflict(ValueError):
    pass


def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.execute('CREATE TABLE IF NOT EXISTS operations '
               '(id INTEGER PRIMARY KEY, key TEXT UNIQUE, fingerprint TEXT NOT NULL, '
               'payload TEXT NOT NULL, result TEXT NOT NULL)')
    return db


def commit_operation(path, key, payload):
    if not isinstance(payload, dict) or set(payload) != {'amount'} or type(payload['amount']) is not int:
        raise ValueError('Expected an object containing one integer amount')
    encoded = json.dumps(payload, sort_keys=True, separators=(',', ':'))
    fingerprint = hashlib.sha256(encoded.encode()).hexdigest()
    db = connect(path)
    try:
        with db:
            db.execute('BEGIN IMMEDIATE')
            if key is not None:
                existing = db.execute('SELECT fingerprint, result FROM operations WHERE key=?', (key,)).fetchone()
                if existing:
                    if existing[0] != fingerprint:
                        raise PayloadConflict('Idempotency key already used with another payload')
                    return json.loads(existing[1])
            row = db.execute('INSERT INTO operations(key,fingerprint,payload,result) VALUES (?,?,?,?)',
                             (key, fingerprint, encoded, '{}'))
            result = {'operation_id': row.lastrowid, 'amount': payload['amount']}
            db.execute('UPDATE operations SET result=? WHERE id=?', (json.dumps(result), row.lastrowid))
        return result
    finally:
        db.close()


@contextmanager
def serve(path):
    # Schema creation happens before handlers start.
    connect(path).close()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if self.path != '/operations':
                self.send_error(404)
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 4096:
                    raise ValueError('Body must contain 1 to 4096 bytes')
                payload = json.loads(self.rfile.read(length))
                result = commit_operation(path, self.headers.get('Idempotency-Key'), payload)
            except PayloadConflict as exc:
                self.send_error(409, str(exc))
                return
            except ValueError:
                self.send_error(400, 'Invalid payload')
                return
            if self.headers.get('X-Drop-Response') == 'yes':
                # The transaction above has committed before this deliberate fault.
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)
                return
            body = json.dumps(result).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}/operations'
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def request(url, key=None, amount=10, drop=False):
    headers = {'Content-Type': 'application/json'}
    if key is not None:
        headers['Idempotency-Key'] = key
    if drop:
        headers['X-Drop-Response'] = 'yes'
    req = Request(url, data=json.dumps({'amount': amount}).encode(), headers=headers)
    try:
        with urlopen(req, timeout=10) as response:
            return {'status': response.status, 'result': json.load(response)}
    except RemoteDisconnected:
        return {'status': 'response_lost'}
    except HTTPError as exc:
        status = exc.code
        exc.close()
        return {'status': status}


def experiment(root, keyed):
    path = root / ('keyed.sqlite' if keyed else 'baseline.sqlite')
    key = 'operation-1' if keyed else None
    with serve(path) as url:
        first = request(url, key, drop=True)
    # A new HTTP server and SQLite connections reopen the same durable database.
    with serve(path) as url:
        retry = request(url, key)
        with ThreadPoolExecutor(max_workers=8) as pool:
            duplicates = list(pool.map(lambda _: request(url, key), range(8)))
        conflict = request(url, key, amount=11) if keyed else None
    db = connect(path)
    try:
        committed = db.execute('SELECT COUNT(*) FROM operations').fetchone()[0]
    finally:
        db.close()
    return {'client_attempts': 11 if keyed else 10, 'committed_operations': committed,
            'first_attempt': first, 'retry_after_restart': retry,
            'concurrent_duplicates': duplicates, 'changed_payload': conflict}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='idempotency-replay-') as directory:
        root = Path(directory)
        report = {'fixture': 'synthetic loopback ledger API with deliberate response loss',
                  'baseline': experiment(root, False), 'idempotent': experiment(root, True)}
    text = json.dumps(report, indent=2) + '\n'
    if args.output:
        args.output.write_text(text)
    print(text, end='')


if __name__ == '__main__':
    main()
