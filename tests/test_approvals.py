"""Tests for approval-group splitting and the sign-off ledger."""

import unittest

from grantmap.approvals import ApprovalGroup, GroupState, SignOffLedger, build_groups
from grantmap.inventory import Permission
from grantmap.proposal import Contract, Increment


def grant(service: str, scope: str, operation: str, owner='team') -> Increment:
    permission = Permission(scope, operation)
    return Increment(service, owner, permission, 'grant', (), ('role',))


class GroupTests(unittest.TestCase):
    def test_unbound_permissions_become_minimal_single_permission_groups(self):
        groups = build_groups([grant('svc', 'a', 'read'), grant('svc', 'b', 'submit')])
        self.assertEqual([g.scopes for g in groups], [('a',), ('b',)])
        self.assertFalse(any(g.indivisible for g in groups))

    def test_contract_merges_bound_permissions_into_one_group(self):
        increments = [grant('svc', 'a', 'read'), grant('svc', 'b', 'submit'),
                      grant('svc', 'c', 'read')]
        contract = Contract('svc', (Permission('a', 'read'), Permission('b', 'submit')))
        groups = build_groups(increments, (contract,))
        bound = next(g for g in groups if g.indivisible)
        self.assertEqual(set(bound.scopes), {'a', 'b'})
        self.assertEqual([g.scopes for g in groups if not g.indivisible], [('c',)])

    def test_groups_are_separated_by_service(self):
        groups = build_groups([grant('one', 'a', 'read'), grant('two', 'a', 'read')])
        self.assertEqual(sorted(g.service for g in groups), ['one', 'two'])


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.group = ApprovalGroup('svc-g1', 'svc', 'team',
                                   (Permission('a', 'read'), Permission('b', 'submit')),
                                   ('a', 'b'), True)
        self.ledger = SignOffLedger()

    def test_ready_only_when_every_domain_signed(self):
        self.ledger.sign('a', 'ok')
        self.assertEqual(self.ledger.state(self.group), GroupState.WAITING)
        self.assertEqual(self.ledger.missing(self.group), ('b',))
        self.ledger.sign('b', 'ok')
        self.assertEqual(self.ledger.state(self.group), GroupState.READY)

    def test_withdrawal_blocks_and_supersedes_signature(self):
        self.ledger.sign('a', 'ok')
        self.ledger.withdraw('a', 'retracted')
        self.assertEqual(self.ledger.status('a'), GroupState.BLOCKED)
        self.assertEqual(self.ledger.state(self.group), GroupState.BLOCKED)
        self.assertEqual(self.ledger.withdrawn_from(self.group), ('a',))

    def test_resigning_clears_withdrawal(self):
        self.ledger.withdraw('a', 'retracted')
        self.ledger.sign('a', 're-attested')
        self.assertEqual(self.ledger.status('a'), GroupState.READY)
        self.assertEqual(self.ledger.withdrawn_from(self.group), ())
        self.assertEqual(self.ledger.state(self.group), GroupState.WAITING)


if __name__ == '__main__':
    unittest.main()
