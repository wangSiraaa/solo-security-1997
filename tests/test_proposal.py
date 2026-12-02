"""Tests for the proposal desk: resolved diffs, cancellation, contracts."""

import unittest
from pathlib import Path

from grantmap.inventory import Permission, load
from grantmap.proposal import Contract, load_proposal, review

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / 'examples'


class ProposalTests(unittest.TestCase):
    def setUp(self):
        self.base = load(EXAMPLES / 'grants.json')

    def test_increments_are_real_effective_changes_with_identities_and_domains(self):
        result = load_proposal(self.base, EXAMPLES / 'proposal-workshop-4.json')
        grants = {(i.service, i.permission, i.scope) for i in result.increments}
        self.assertIn(('assembler', Permission('alpha-catalog', 'read'), 'alpha-catalog'), grants)
        self.assertIn(('dock-kiosk', Permission('alpha-catalog', 'read'), 'alpha-catalog'), grants)
        self.assertIn(('dock-kiosk', Permission('beta-ledger', 'submit'), 'beta-ledger'), grants)
        self.assertIn(('vault-console', Permission('alpha-catalog', 'read'), 'alpha-catalog'), grants)
        self.assertIn(('vault-console', Permission('beta-ledger', 'submit'), 'beta-ledger'), grants)
        assembler = next(i for i in result.increments if i.service == 'assembler')
        self.assertEqual(assembler.owner, 'south')
        self.assertEqual(assembler.candidate_sources, ('alpha-reader',))
        # Unchanged services produce no increments.
        self.assertFalse(any(i.service == 'notifier' for i in result.increments))

    def test_contract_keeps_two_capabilities_in_one_indivisible_group(self):
        result = load_proposal(self.base, EXAMPLES / 'proposal-workshop-4.json')
        vault = result.groups_for('vault-console')
        self.assertEqual(len(vault), 1)
        self.assertTrue(vault[0].indivisible)
        self.assertEqual(set(vault[0].scopes), {'alpha-catalog', 'beta-ledger'})
        kiosk = result.groups_for('dock-kiosk')
        self.assertEqual(len(kiosk), 2)
        self.assertFalse(any(group.indivisible for group in kiosk))
    def test_edge_covering_existing_permission_cancels_the_application(self):
        result = load_proposal(self.base, EXAMPLES / 'proposal-duplicate-edge.json')
        self.assertEqual(result.increments, ())
        self.assertEqual([line.service for line in result.canceled], ['inspector'])
        self.assertEqual(result.groups, ())

    def test_contract_cannot_bind_permission_that_is_not_an_increment(self):
        candidate = _candidate_inventory(EXAMPLES / 'proposal-workshop-4.json')
        bad = Contract('assembler', (Permission('alpha-catalog', 'read'),
                                     Permission('never', 'granted')))
        with self.assertRaisesRegex(ValueError, 'absent from its increments'):
            review(self.base, candidate, (bad,), 'bad')

    def test_base_revision_mismatch_is_rejected(self):
        from grantmap.inventory import Inventory
        older = Inventory('workshop-2', self.base.services, self.base.roles)
        with self.assertRaisesRegex(ValueError, 'targets workshop-3'):
            load_proposal(older, EXAMPLES / 'proposal-workshop-4.json')


def _candidate_inventory(proposal_path):
    from grantmap.inventory import load_dict
    import json
    raw = json.loads(Path(proposal_path).read_text(encoding='utf-8'))
    return load_dict(raw['candidate'])


if __name__ == '__main__':
    unittest.main()
