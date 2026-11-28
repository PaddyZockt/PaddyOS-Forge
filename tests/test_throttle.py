"""Pause zwischen Query-Befehlen: so schnell wie der Server erlaubt, nie schneller."""
import unittest
from unittest.mock import patch
from query import Query, QueryError


def query(responses):
    q = object.__new__(Query)
    q.sent = []

    def exchange(command):
        q.sent.append(command)
        answer = responses.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    q._exchange = exchange
    return q


def limits(commands, seconds):
    return f'serverinstance_serverquery_flood_commands={commands} serverinstance_serverquery_flood_time={seconds}'


class ThrottleTests(unittest.TestCase):
    def test_default_limit_allows_faster_reading_with_reserve(self):
        q = query([limits(10, 3)])
        self.assertAlmostEqual(q.tune_throttle(), 0.36)
        self.assertLess(3 / q.interval, 10)

    def test_strict_limit_never_exceeds_safe_interval(self):
        self.assertEqual(query([limits(1, 30)]).tune_throttle(), Query.SAFE_INTERVAL)

    def test_generous_limit_keeps_a_minimum_pause(self):
        self.assertEqual(query([limits(1000, 1)]).tune_throttle(), Query.FASTEST_INTERVAL)

    def test_unreadable_limit_stays_safe(self):
        for answer in ('x=1', limits(0, 3), QueryError(2568, 'no permission')):
            self.assertEqual(query([answer]).tune_throttle(), Query.SAFE_INTERVAL)

    def test_flood_error_slows_down_and_repeats_a_read_once(self):
        q = query([limits(10, 3), QueryError(524, 'flooding'), 'sgid=6'])
        q.tune_throttle()
        with patch('query.time.sleep') as sleep:
            self.assertEqual(q.run('servergrouplist'), [dict(sgid='6')])
        sleep.assert_called_once_with(3)
        self.assertEqual(q.interval, Query.SAFE_INTERVAL)
        self.assertEqual(len(q.sent), 3)

    def test_writes_are_never_repeated(self):
        q = query([QueryError(524, 'flooding')])
        q.interval = 0.36
        with self.assertRaises(QueryError):
            q.mutate('serveredit', virtualserver_name='x')
        self.assertEqual(len(q.sent), 1)
