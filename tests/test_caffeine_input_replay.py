import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch
from uuid import UUID

from core import alertness_data, caffeine_recommendation


TAIPEI = timezone(timedelta(hours=8))
SUBJECT = UUID(int=1)
P0 = 263.4019920322503
PARAMS = (str(SUBJECT), 1.0, 1.25, 0.09, P0)


def at(hour, minute=0):
    return datetime(2026, 11, 6, hour, minute, tzinfo=TAIPEI)


def replay(module, *, intake=True, intake_at=None, personalized=True, query_id=SUBJECT, supplied=None):
    """Exercise the real calculation; only database I/O and its clock are stubbed."""
    now = at(16, 8)
    conn = Mock()
    cur = conn.cursor.return_value
    cur.fetchone.return_value = (now,)

    def rows():
        sql = ' '.join(cur.execute.call_args.args[0].split())
        if 'SELECT user_id, m_c' in sql:
            if not personalized:
                return []
            # The pre-Dec 6 calculator reads trait as well; the graph does not.
            if 'trait_alertness' in sql:
                return [(*PARAMS[:-1], P0 - 270, P0)]
            return [PARAMS]
        if sql.startswith('SELECT user_id, target_start_time'):
            return [(str(SUBJECT), at(10), at(12, 30)), (str(SUBJECT), at(14), at(17, 30))]
        if sql.startswith('SELECT target_start_time'):
            return [(at(10), at(12, 30)), (at(14), at(17, 30))]
        if sql.startswith('SELECT user_id, sleep_start_time'):
            return [(str(SUBJECT), at(0), at(7))]
        if sql.startswith('SELECT sleep_start_time'):
            return [(at(0), at(7))]
        if sql.startswith('SELECT taking_timestamp'):
            return [(intake_at or at(8, 30), 61)] if intake else []
        if sql.startswith('SELECT recommended_caffeine_amount'):
            return []
        raise AssertionError(sql)

    cur.fetchall.side_effect = rows
    run = (module.run_caffeine_recommendation if module is caffeine_recommendation
           else module.run_alertness_data)
    with patch.object(module, 'execute_values') as write:
        run(conn, supplied, only_user_id=query_id, reference_time=now, force=True)
        return write.call_args.args[2]


def schedule(**kwargs):
    return [(r[2], r[1]) for r in replay(caffeine_recommendation, **kwargs)]


class CaffeineInputReplayTests(unittest.TestCase):
    def test_november_6_pre_december_api_replay(self):
        # UUID request, string database key, 61 mg at 08:30. This reproduces
        # the historical output, not a clinical assessment of the dose.
        self.assertEqual(schedule(), [(at(17), 125)])
        self.assertEqual(schedule(intake=False), [(at(17), 125)])
        self.assertEqual(schedule(query_id=str(SUBJECT)), [(at(17), 100)])

    def test_legacy_lookback_boundary_for_afternoon_target(self):
        self.assertEqual(schedule(intake_at=at(8, 59)), [(at(17), 125)])
        self.assertEqual(schedule(intake_at=at(9)), [(at(17), 100)])

    def test_matching_keys_and_in_window_intake_keep_1700_slot(self):
        for intake, personalized, expected in [
            (False, False, 125), (True, False, 100),
            (False, True, 100), (True, True, 50),
        ]:
            with self.subTest(intake=intake, personalized=personalized):
                self.assertEqual(schedule(intake=intake, intake_at=at(9), personalized=personalized,
                                          query_id=str(SUBJECT)),
                                 [(at(17), expected)])

    def test_legacy_batch_requires_matching_key_types(self):
        supplied = {SUBJECT: dict(m_c=1.0, k_a=1.25, k_c=0.09, trait=P0-270, p0_value=P0)}
        self.assertEqual(schedule(query_id=SUBJECT, supplied=supplied), [(at(17), 100)])
        self.assertEqual(schedule(query_id=str(SUBJECT), supplied=supplied), [(at(17), 125)])

    def test_another_users_parameters_never_match(self):
        supplied = {UUID(int=2): dict(m_c=1.0, k_a=1.25, k_c=0.09, trait=P0-270, p0_value=P0)}
        self.assertEqual(schedule(supplied=supplied), [(at(17), 125)])

    def test_graph_uses_same_personal_baseline_and_morning_intake(self):
        hours = {r[1]: r for r in replay(alertness_data)}
        end = hours[at(18)]
        self.assertAlmostEqual(end[5], P0)  # trait is already included
        self.assertAlmostEqual(end[7], 350.399440145)
        self.assertAlmostEqual(end[8], 309.096838249)


if __name__ == '__main__':
    unittest.main()
