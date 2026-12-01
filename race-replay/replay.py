"""Replay an explicitly instrumented counter race on a loopback HTTP server."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from urllib.request import urlopen

DEFAULT_SCHEDULE = ['A.read', 'B.read', 'A.write', 'B.write']


def validate_schedule(schedule):
    if not isinstance(schedule, list) or len(schedule) != 4 or set(schedule) != set(DEFAULT_SCHEDULE):
        raise ValueError('Schedule must contain A.read, A.write, B.read, B.write exactly once')
    for request in ('A', 'B'):
        if schedule.index(f'{request}.read') > schedule.index(f'{request}.write'):
            raise ValueError(f'{request}.read must precede {request}.write')


def replay(schedule, atomic=False):
    validate_schedule(schedule)
    reached = {name: threading.Event() for name in schedule}
    released = {name: threading.Event() for name in schedule}
    completed = {name: threading.Event() for name in schedule}
    lock = threading.Lock()
    state = {'counter': 0, 'events': []}

    def gate(name):
        reached[name].set()
        if not released[name].wait(5):
            raise TimeoutError(f'Gate {name} was never released')

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            request = self.path.removeprefix('/increment/')
            if request not in ('A', 'B'):
                self.send_error(404)
                return
            try:
                gate(f'{request}.read')
                with lock:
                    snapshot = state['counter']
                    state['events'].append({'gate': f'{request}.read', 'value': snapshot})
                completed[f'{request}.read'].set()
                gate(f'{request}.write')
                with lock:
                    state['counter'] = state['counter'] + 1 if atomic else snapshot + 1
                    state['events'].append({'gate': f'{request}.write', 'value': state['counter']})
                completed[f'{request}.write'].set()
                self.send_response(204)
                self.end_headers()
            except TimeoutError:
                self.send_error(503, 'Replay gate timeout')

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    serving = threading.Thread(target=server.serve_forever, daemon=True)
    serving.start()

    def send(request):
        url = f'http://127.0.0.1:{server.server_port}/increment/{request}'
        with urlopen(url, data=b'', timeout=10) as response:
            return response.status

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            requests = [pool.submit(send, request) for request in ('A', 'B')]
            try:
                for name in schedule:
                    if not reached[name].wait(5):
                        raise TimeoutError(f'Request did not reach {name}')
                    released[name].set()
                    if not completed[name].wait(5):
                        raise TimeoutError(f'Operation {name} did not complete')
                statuses = [future.result() for future in requests]
            finally:
                for event in released.values():
                    event.set()
    finally:
        server.shutdown()
        server.server_close()
        serving.join()
    return {
        'mode': 'atomic' if atomic else 'read-modify-write',
        'initial_counter': 0, 'expected_counter': 2,
        'final_counter': state['counter'],
        'invariant_preserved': state['counter'] == 2,
        'events': state['events'], 'http_statuses': statuses,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--schedule', type=Path, default=Path(__file__).with_name('schedule.json'))
    parser.add_argument('--output', type=Path, help='Also save the measured JSON report')
    args = parser.parse_args()
    schedule = json.loads(args.schedule.read_text())
    validate_schedule(schedule)
    report = {'fixture': 'synthetic instrumented loopback HTTP counter', 'schedule': schedule,
              'baseline': replay(schedule), 'atomic': replay(schedule, atomic=True)}
    rendered = json.dumps(report, indent=2) + '\n'
    if args.output:
        args.output.write_text(rendered)
    print(rendered, end='')


if __name__ == '__main__':
    main()
