"""Exercise the HTTP contract with an isolated SQL database and two owners."""
import unittest
from unittest.mock import patch
from uuid import uuid4

import test_auth_authorization as auth
from app import models


class RecordSyncTests(unittest.TestCase):
    setUp = auth.AuthorizationTests.setUp
    tearDown = auth.AuthorizationTests.tearDown
    login = auth.AuthorizationTests.login

    def key(self):
        return {**self.headers, 'Idempotency-Key': str(uuid4())}

    def create(self, kind, fields, headers=None):
        return self.client.post(f'/users_{kind}/', headers=headers or self.headers,
                                json={'user_id': str(self.a), **fields})

    def test_all_history_routes_replay_edits_and_deletes_without_recalculating(self):
        for kind, fields, edits in [
            ('intake', dict(drink_name='Cup', caffeine_amount=95, taking_timestamp='2026-12-10T03:00:00Z'),
             dict(caffeine_amount=49)),
            ('sleep', dict(sleep_start_time='2026-12-09T14:00:00Z', sleep_end_time='2026-12-09T22:00:00Z'),
             dict(sleep_end_time='2026-12-09T23:00:00Z')),
            ('wake', dict(target_start_time='2026-12-10T02:00:00Z', target_end_time='2026-12-10T04:00:00Z'),
             dict(target_end_time='2026-12-10T05:00:00Z')),
        ]:
            with self.subTest(kind=kind), patch('app.main.trigger_calculation', return_value={'status':'ok'}) as calc:
                base = f'/users_{kind}/'
                create_key = self.key()
                created = self.create(kind, fields, create_key)
                self.assertEqual(created.status_code, 200, created.text)
                old = created.json()['id']
                self.assertEqual(self.create(kind, fields, create_key).json()['id'], old)
                key = self.key()
                payload = {**fields, **edits}
                url = base + str(old)
                first = self.client.put(url, headers=key, json=payload)
                self.assertEqual(first.status_code, 200, first.text)
                new = first.json()['id']
                self.assertNotEqual(new, old)
                replay = self.client.put(url, headers=key, json=payload)
                self.assertEqual(replay.json()['id'], new)
                self.assertEqual(replay.json()['calculation']['status'], 'already_saved')
                self.assertEqual(self.client.put(url, headers=key, json=fields).status_code, 409)
                self.assertEqual(self.client.put(url, headers=self.key(), json=fields).status_code, 409)
                self.assertEqual(self.client.put(url, headers=self.headers, json=fields).status_code, 404)
                rows = self.client.get(base, headers=self.headers).json()
                self.assertEqual([(r['id'], r['edited_from_id']) for r in rows], [(new, old)])
                self.assertEqual(self.client.delete(base+str(new), headers=key).status_code, 409)
                delete_key = self.key()
                for _ in range(2):
                    self.assertEqual(self.client.delete(base+str(new), headers=delete_key).status_code, 200)
                self.assertEqual(self.client.get(base, headers=self.headers).json(), [])
                self.assertEqual(calc.call_count, 3)

    def test_day_versions_and_delayed_replay_never_overwrite_another_phone(self):
        for kind in ('wake','sleep'):
            url = f'/users_{kind}/replace_day'
            day = '2026-12-08' if kind == 'sleep' else '2026-12-07'
            def body(start, ids):
                return dict(user_id=str(self.a), day=day, expected_ids=ids, periods=[
                    dict(start=day+'T0'+str(start)+':00:00Z', end=day+'T07:00:00Z')])
            key = self.key()
            first = self.client.post(url, headers=key, json=body(1, []))
            self.assertEqual(first.status_code, 200, first.text)
            ids = first.json()['ids']
            second = self.client.post(url, headers=self.key(), json=body(2, ids))
            self.assertEqual(second.status_code, 200, second.text)
            self.assertEqual(self.client.post(url, headers=self.key(), json=body(3, ids)).status_code, 409)
            self.assertEqual(self.client.post(url, headers=key, json=body(3, [])).status_code, 409)
            self.assertEqual(self.client.post(url, headers=key, json=body(1, [])).json()['ids'], ids)
            active = self.client.get(f'/users_{kind}/', headers=self.headers).json()
            self.assertEqual([r['id'] for r in active], second.json()['ids'])

    @patch('app.main.trigger_calculation', return_value={'status': 'ok'})
    def test_recovery_follows_only_owned_revisions_and_never_writes(self, calc):
        fields = dict(drink_name='Cup', caffeine_amount=95, taking_timestamp='2026-12-10T03:00:00Z')
        root = self.create('intake', fields, self.key()).json()['id']
        url = f'/users_intake/{root}'
        def read():
            return self.client.get(url, headers=self.headers)

        self.assertEqual(read().json()['id'], root)
        latest = root
        first_key = self.key()
        for amount in [49, 52, 80]:
            fields['caffeine_amount'] = amount
            headers = first_key if amount == 49 else self.key()
            latest = self.client.put(f'/users_intake/{latest}', headers=headers, json=fields).json()['id']
        replay = self.client.put(url, headers=first_key, json={**fields, 'caffeine_amount': 49})
        self.assertEqual(replay.status_code, 409)
        self.assertEqual(replay.json()['detail'], 'record_version_conflict')
        self.create('intake', fields, self.key())  # an unrelated but identical drink
        response = read()
        self.assertEqual(response.json()['id'], latest)
        self.assertEqual(response.json()['caffeine_amount'], 80)
        self.assertEqual(response.json()['taking_timestamp'], '2026-12-10T03:00:00Z')
        self.assertIn('no-store', response.headers['cache-control'])
        other = {'Authorization': 'Bearer '+self.login('b@example.com')['access_token']}
        self.assertEqual(self.client.get(url, headers=other).status_code, 404)
        self.assertEqual(self.client.get(url, headers=self.headers, params={'user_id': str(self.b)}).status_code, 403)
        self.assertEqual(calc.call_count, 5)
        self.assertEqual(self.client.delete(f'/users_intake/{latest}', headers=self.key()).status_code, 200)
        self.assertEqual(read().status_code, 404)
        self.assertEqual(self.client.put(url, headers=first_key, json={**fields, 'caffeine_amount': 49}).status_code, 409)
        self.assertEqual(calc.call_count, 6)

    def test_unrelated_owner_cannot_replay_and_receipt_is_atomic(self):
        fields = dict(drink_name='Cup', caffeine_amount=95, taking_timestamp='2026-12-12T03:00:00Z')
        original = self.create('intake', fields).json()['id']
        url = f'/users_intake/{original}'
        key = self.key()
        payload = {**fields, 'caffeine_amount': 49}
        with patch.object(self.db, 'commit', side_effect=RuntimeError('commit unavailable')):
            self.assertEqual(self.client.put(url, headers=key, json=payload).status_code, 500)
        self.assertEqual(self.db.query(models.RecordReceipt).count(), 0)
        self.assertEqual(self.db.query(models.UsersRealTimeIntake).count(), 1)
        self.assertTrue(self.db.get(models.UsersRealTimeIntake, original).is_active)
        self.assertEqual(self.client.put(url, headers=key, json=payload).status_code, 200)
        other = {**key, 'Authorization': 'Bearer '+self.login('b@example.com')['access_token']}
        self.assertEqual(self.client.put(url, headers=other, json=payload).status_code, 404)
        self.assertEqual(self.db.query(models.RecordReceipt).count(), 1)
        self.assertEqual(self.db.query(models.UsersRealTimeIntake).count(), 2)
        self.assertFalse(self.db.get(models.UsersRealTimeIntake, original).is_active)
