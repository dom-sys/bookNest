"""Subsystem 4 (Reviews, Warnings & Conduct): review, taboo and warning rules."""
import tempfile
import unittest

from booknest.moderation import filter_comment
from booknest.seed import populate
from booknest.services import BookNest

BAD = 'idiot idiot idiot idiot'   # 4 taboo words -> blocked


class Reviews(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.svc = BookNest(self.temp.name)
        populate(self.svc)
        with self.svc.store.transaction() as s:
            for uid, role in (('u', 'RC'), ('admin', 'SU')):
                s['users'].append({
                    'id': uid, 'username': uid, 'name': uid.title(), 'role': role,
                    'status': 'Active', 'balance': 0, 'warnings': 0, 'purchases': 0,
                    'spent': 0, 'suspension_reason': '', 'biometrics': False})
            self.svc._ledger(s, s['users'][0], 10000, 'deposit')
        self.svc.session.authenticate('u')

    def state(self):
        return self.svc.store.snapshot()

    def user(self, uid='u'):
        return next(u for u in self.state()['users'] if u['id'] == uid)

    def set_user(self, uid='u', **fields):
        with self.svc.store.transaction() as s:
            self.svc._user(s, uid).update(fields)

    # --- ported from the zip's test_booknest.py ---

    def test_weighted_review_and_edit(self):
        self.svc.checkout(['book-1'])
        self.svc.review('book-1', 5, 'Great')
        self.assertEqual(self.state()['reviews'][0]['weight'], 2)
        self.svc.review('book-1', 4, 'Updated')
        self.assertEqual(len(self.state()['reviews']), 1)
        self.svc.session.logout()
        self.svc.review('book-1', 1, 'Poor')
        rating, count = self.svc.rating(self.state(), 'book-1')
        self.assertEqual((rating, count), (3, 2))

    def test_taboo_obfuscation_and_whole_words(self):
        masked, count = filter_comment('STUUUP1D stupidly $tupid', ['stupid'])
        self.assertEqual((masked, count), ('******** stupidly ******', 2))

    def test_visitor_one_review_per_session(self):
        self.svc.session.logout()
        self.svc.review('book-1', 4, 'Good')
        with self.assertRaises(ValueError):
            self.svc.review('book-1', 3, 'Again')

    def test_blocked_review_not_published(self):
        self.assertFalse(self.svc.review('book-1', 1, BAD))
        self.assertEqual(self.state()['reviews'], [])
        self.assertEqual(self.state()['moderation_log'][-1]['action'], 'blocked')

    # --- new: warning rules decided 12/9 (FR-32) ---

    def test_rc_suspended_at_third_warning(self):
        for _ in range(2):
            self.svc.review('book-1', 1, BAD)
        self.assertEqual(self.user()['status'], 'Active')
        self.svc.review('book-1', 1, BAD)
        self.assertEqual((self.user()['status'], self.user()['warnings']), ('Suspended', 3))
        self.assertIsNone(self.svc.me())

    def test_vc_demoted_at_third_warning_then_suspended_next(self):
        self.set_user(role='VC', warnings=2)
        self.svc.review('book-1', 1, BAD)
        self.assertEqual((self.user()['role'], self.user()['status'], self.user()['warnings']),
                         ('RC', 'Active', 3))
        self.svc.review('book-1', 1, BAD)
        self.assertEqual((self.user()['status'], self.user()['warnings']), ('Suspended', 4))

    def test_su_exempt(self):
        self.svc.session.logout()
        self.svc.session.authenticate('admin')
        for _ in range(5):
            self.svc.review('book-1', 1, BAD)
        admin = self.user('admin')
        self.assertEqual((admin['role'], admin['status'], admin['warnings']), ('SU', 'Active', 5))

    def test_visitor_gets_no_warning(self):
        self.svc.session.logout()
        self.assertFalse(self.svc.review('book-1', 1, BAD))
        self.assertTrue(all(u['warnings'] == 0 for u in self.state()['users']))

    def test_masked_review_still_published(self):
        self.assertTrue(self.svc.review('book-1', 4, 'what an idiot'))
        self.assertEqual(self.state()['reviews'][0]['comment'], 'what an *****')
        self.assertEqual(self.user()['warnings'], 0)


if __name__ == '__main__':
    unittest.main()