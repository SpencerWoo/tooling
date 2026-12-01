import itertools
import unittest

from replay import DEFAULT_SCHEDULE, replay, validate_schedule


class ReplayTests(unittest.TestCase):
    def test_saved_schedule_reproduces_lost_update(self):
        for _ in range(3):
            result = replay(DEFAULT_SCHEDULE)
            self.assertEqual(result['final_counter'], 1)
            self.assertFalse(result['invariant_preserved'])
            self.assertEqual([event['gate'] for event in result['events']], DEFAULT_SCHEDULE)
            self.assertEqual(result['http_statuses'], [204, 204])

    def test_atomic_update_preserves_every_valid_interleaving(self):
        for schedule in itertools.permutations(DEFAULT_SCHEDULE):
            schedule = list(schedule)
            if any(schedule.index(f'{request}.read') > schedule.index(f'{request}.write')
                   for request in ('A', 'B')):
                continue
            with self.subTest(schedule=schedule):
                self.assertEqual(replay(schedule, atomic=True)['final_counter'], 2)

    def test_serial_baseline_preserves_counter(self):
        self.assertEqual(replay(['A.read', 'A.write', 'B.read', 'B.write'])['final_counter'], 2)

    def test_invalid_schedules_fail_before_starting_server(self):
        for schedule in ([], DEFAULT_SCHEDULE + ['A.read'], ['A.write', 'A.read', 'B.read', 'B.write']):
            with self.subTest(schedule=schedule), self.assertRaises(ValueError):
                validate_schedule(schedule)


if __name__ == '__main__':
    unittest.main()
