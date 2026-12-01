import tempfile
from pathlib import Path
import unittest

from replay import experiment


class ReplayTests(unittest.TestCase):
    def test_key_survives_response_loss_restart_and_concurrent_retries(self):
        with tempfile.TemporaryDirectory() as directory:
            result = experiment(Path(directory), True)
        self.assertEqual(result['first_attempt']['status'], 'response_lost')
        self.assertEqual(result['committed_operations'], 1)
        self.assertEqual(result['changed_payload']['status'], 409)
        original = result['retry_after_restart']['result']
        for response in result['concurrent_duplicates']:
            self.assertEqual(response, {'status': 200, 'result': original})

    def test_baseline_duplicates_committed_operation(self):
        with tempfile.TemporaryDirectory() as directory:
            result = experiment(Path(directory), False)
        self.assertEqual(result['first_attempt']['status'], 'response_lost')
        self.assertEqual(result['committed_operations'], 10)


if __name__ == '__main__':
    unittest.main()
