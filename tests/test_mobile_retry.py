import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from uuid import uuid4

import test_auth_authorization as authorization
from app import models


class MobileRetryTests(unittest.TestCase):
    setUp = authorization.AuthorizationTests.setUp
    tearDown = authorization.AuthorizationTests.tearDown
    login = authorization.AuthorizationTests.login

    def submit(self, key, amount=80, *, owner=None, headers=None):
        request_headers = dict(headers or self.headers)
        if key is not None:
            request_headers['Idempotency-Key'] = str(key)
        return self.client.post('/users_intake/', headers=request_headers, json={
            'user_id': str(owner or self.a), 'drink_name': 'QA Cup',
            'taking_timestamp': '2026-12-14T04:00:00Z', 'caffeine_amount': amount,
        })

    def test_lost_ack_retries_once_but_second_cup_is_distinct(self):
        key = uuid4()
        with patch('app.main.trigger_calculation', return_value={'status': 'ok'}) as calculate:
            first = self.submit(key)
            self.assertEqual(first.status_code, 200, first.text)
            retry = self.submit(key)
            self.assertEqual(retry.status_code, 200, retry.text)
            self.assertEqual(first.json()['id'], retry.json()['id'])
            self.assertEqual(calculate.call_count, 1)
            self.assertNotEqual(self.submit(uuid4()).json()['id'], first.json()['id'])
            self.assertEqual(calculate.call_count, 2)
        self.assertEqual(self.db.query(models.UsersRealTimeIntake).count(), 2)

    def test_mismatched_or_deleted_submission_is_not_recreated(self):
        key = uuid4()
        entry_id = self.submit(key).json()['id']
        self.assertEqual(self.submit(key, 55).status_code, 409)
        result = self.client.delete(f'/users_intake/{entry_id}', headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.submit(key).status_code, 409)
        self.assertEqual(self.db.query(models.UsersRealTimeIntake).filter_by(is_active=True).count(), 0)

    def test_operation_id_belongs_to_each_owner(self):
        key = uuid4()
        first = self.submit(key)
        other = self.login('b@example.com')
        second = self.submit(key, owner=self.b, headers={'Authorization': 'Bearer ' + other['access_token']})
        self.assertNotEqual(first.json()['id'], second.json()['id'])

    def test_no_key_keeps_legacy_semantics(self):
        self.assertNotEqual(self.submit(None).json()['id'], self.submit(None).json()['id'])
        self.assertEqual(self.db.query(models.IntakeSubmission).count(), 0)

    def test_interrupted_or_empty_pvt_does_not_update_personalization(self):
        data = {'user_id': str(self.a), 'mean_rt': 268, 'lapses': 0, 'false_starts': 0,
                'kss_level': 4, 'device': 'Mobile PVT-B 3min',
                'test_at': datetime.now(timezone.utc).isoformat()}
        with patch('app.main.update_user_params') as update:
            for metadata, status in [({'interrupted': True}, 400), ({'valid_responses': 0}, 422)]:
                result = self.client.post('/users_pvt/', headers=self.headers, json={**data, **metadata})
                self.assertEqual(result.status_code, status, result.text)
            update.assert_not_called()
        self.assertEqual(self.db.query(models.UsersPVTResults).count(), 0)
