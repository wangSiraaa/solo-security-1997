"""Tests for the release post: channels, gates, trials and real boundaries."""

import unittest
from pathlib import Path

from grantmap.approvals import GroupState, SignOffLedger
from grantmap.clients import Client, ClientKind, Registry, Window
from grantmap.inventory import Permission, load
from grantmap.proposal import load_proposal
from grantmap.release import ReleasePost, ReleaseRefused
from grantmap.state import build_post

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / 'examples'
ALPHA = Permission('alpha-catalog', 'read')
BETA = Permission('beta-ledger', 'submit')


def make_post(alpha_signed=True, beta_signed=False, windows=(), present=True):
    base = load(EXAMPLES / 'grants.json')
    review = load_proposal(base, EXAMPLES / 'proposal-workshop-4.json')
    from grantmap.inventory import load_dict
    import json
    candidate = load_dict(json.loads(
        (EXAMPLES / 'proposal-workshop-4.json').read_text(encoding='utf-8'))['candidate'])
    signed = {}
    if alpha_signed:
        signed['alpha-catalog'] = 'signed'
    if beta_signed:
        signed['beta-ledger'] = 'signed'
    ledger = SignOffLedger(signed=signed)
    registry = Registry([
        Client('assembler-entry', ClientKind.STANDARD, 'assembler', 'north-hall', present),
        Client('terminal-7', ClientKind.OVERLAY, 'dock-kiosk', 'north-gate', present),
        Client('terminal-8', ClientKind.OVERLAY, 'dock-kiosk', 'north-gate', present=False),
        Client('vault-machine', ClientKind.STATIC, 'vault-console', 'vault', present),
        Client('legacy-board', ClientKind.STATIC, 'vault-console', 'north-hall', present,
               group_enforcement=False),
    ], windows=[Window(site, site in windows) for site in ('north-hall', 'north-gate', 'vault')])
    return ReleasePost(base, review, candidate, ledger, registry), registry, ledger, review


class StandardChannelTests(unittest.TestCase):
    def test_proposal_is_not_an_approval_before_application(self):
        post, _, _, _ = make_post()
        self.assertNotIn(ALPHA, post.boundary('assembler-entry'))
        self.assertFalse(post.trial('assembler-entry', ALPHA).allowed)

    def test_one_agreed_increment_applied_once_at_the_live_entry(self):
        post, _, _, _ = make_post()
        post.apply('assembler-entry', 'assembler-g1')
        self.assertIn(ALPHA, post.boundary('assembler-entry'))
        self.assertTrue(post.trial('assembler-entry', ALPHA).allowed)
        self.assertFalse(post.trial('assembler-entry', BETA).allowed)
        with self.assertRaisesRegex(ReleaseRefused, 'already applied'):
            post.apply('assembler-entry', 'assembler-g1')

    def test_unsigned_group_is_refused(self):
        post, _, _, _ = make_post(alpha_signed=False)
        with self.assertRaisesRegex(ReleaseRefused, 'awaiting domain sign-off'):
            post.apply('assembler-entry', 'assembler-g1')

    def test_absent_client_cannot_be_paired(self):
        post, _, _, _ = make_post(present=False)
        with self.assertRaisesRegex(ReleaseRefused, 'has not checked in'):
            post.apply('assembler-entry', 'assembler-g1')


class OverlayChannelTests(unittest.TestCase):
    def test_slot_is_independent_and_late_terminal_does_not_delay_prepared_one(self):
        post, registry, _, _ = make_post()
        post.apply('terminal-7', 'dock-kiosk-g1')
        self.assertEqual(registry.issued_slots('terminal-7'), ('dock-kiosk-g1',))
        self.assertIn(ALPHA, post.boundary('terminal-7'))
        self.assertNotIn(BETA, post.boundary('terminal-7'))
        # terminal-8 arriving later has no slot yet and never blocked terminal-7.
        self.assertEqual(registry.issued_slots('terminal-8'), ())

    def test_partial_indivisible_or_unsigned_group_cannot_be_tried_early(self):
        post, _, _, _ = make_post()
        with self.assertRaisesRegex(ReleaseRefused, 'awaiting domain sign-off'):
            post.apply('terminal-7', 'dock-kiosk-g2')

    def test_overlay_slot_cannot_be_issued_on_static_machine(self):
        _, registry, _, _ = make_post()
        with self.assertRaisesRegex(ValueError, 'no overlay slot'):
            registry.issue_slot(registry.get('vault-machine'), 'dock-kiosk-g1')

    def test_waiting_records_what_remains_open_for_a_contract(self):
        post, _, _, review = make_post()
        post.apply('terminal-7', 'dock-kiosk-g1')
        waiting = post.waiting_on('terminal-7')
        self.assertIn('dock-kiosk-g2', waiting)
        self.assertEqual(waiting['dock-kiosk-g2'], ('beta-ledger:submit',))


class StaticChannelTests(unittest.TestCase):
    def test_static_package_needs_open_window_and_complete_set(self):
        post, registry, _, _ = make_post()
        with self.assertRaisesRegex(ReleaseRefused, 'window.*closed'):
            post.apply('vault-machine', 'vault-console-g1')
        registry.open_window('vault')
        with self.assertRaisesRegex(ReleaseRefused, 'awaiting domain sign-off'):
            post.apply('vault-machine', 'vault-console-g1')

    def test_whole_package_is_replaced_in_one_shot_when_both_domains_are_ready(self):
        post, registry, _, _ = make_post(beta_signed=True, windows=('vault',))
        post.apply('vault-machine', 'vault-console-g1')
        boundary = post.boundary('vault-machine')
        self.assertEqual({ALPHA, BETA}, set(boundary))

    def test_internal_endorsement_never_grants_static_content_early(self):
        post, registry, _, _ = make_post(beta_signed=True)
        post.endorse('vault-console-g1', 'registrar note')
        self.assertEqual(post.boundary('vault-machine'), {})
        registry.open_window('vault')
        post.apply('vault-machine', 'vault-console-g1')
        self.assertTrue(post.endorsements)

    def test_client_without_group_boundary_cannot_fulfil_indivisible_contract(self):
        post, registry, _, _ = make_post(beta_signed=True, windows=('north-hall',))
        with self.assertRaisesRegex(ReleaseRefused, 'group enablement boundary'):
            post.apply('legacy-board', 'vault-console-g1')


class WithdrawalTests(unittest.TestCase):
    def test_withdrawal_blocks_new_release_but_keeps_recorded_facts(self):
        post, registry, ledger, _ = make_post()
        post.apply('terminal-7', 'dock-kiosk-g1')
        ledger.withdraw('alpha-catalog', 'retracted')
        with self.assertRaisesRegex(ReleaseRefused, 'withdrawn'):
            post.apply('terminal-8', 'dock-kiosk-g1')
        # Already issued power is not retroactively rewritten.
        self.assertIn(ALPHA, post.boundary('terminal-7'))
        blocked = {line.group_id for line in post.plan() if line.state is GroupState.BLOCKED}
        self.assertIn('dock-kiosk-g1', blocked)


class ReplayTests(unittest.TestCase):
    def test_state_file_replays_recorded_applications_for_boundary_query(self):
        # Build a post, apply, serialise the facts, then rebuild from files.
        post, registry, ledger, review = make_post(beta_signed=True, windows=('vault',))
        post.apply('assembler-entry', 'assembler-g1')
        post.apply('terminal-7', 'dock-kiosk-g1')
        post.apply('vault-machine', 'vault-console-g1')
        state = _serialise(ledger, registry, post)
        state_path = EXAMPLES / 'release-state.applied.tmp.json'
        state_path.write_text(state, encoding='utf-8')
        try:
            rebuilt = build_post(EXAMPLES / 'grants.json',
                                 EXAMPLES / 'proposal-workshop-4.json', state_path)
            self.assertIn(ALPHA, rebuilt.boundary('terminal-7'))
            self.assertEqual(
                set(rebuilt.boundary('vault-machine')), {ALPHA, BETA})
        finally:
            state_path.unlink()


def _serialise(ledger, registry, post):
    import json
    clients = [
        {'id': c.client_id, 'kind': c.kind.value, 'service': c.service, 'site': c.site,
         'present': c.present, 'group_enforcement': c.group_enforcement}
        for c in registry._clients.values()
    ]
    windows = [{'site': site, 'open_now': open_now}
               for site, open_now in registry._windows.items()]
    applied = []
    for group_id in sorted(post.applied_groups):
        client_id = post.applications[group_id]
        record = {'client': client_id, 'group': group_id}
        if registry.get(client_id).kind is ClientKind.STATIC:
            record['package'] = [
                {'scope': p.scope, 'operation': p.operation, 'sources': list(src)}
                for p, src in post.boundary(client_id).items()
            ]
        applied.append(record)
    return json.dumps({
        'signoffs': ledger.as_dict(), 'clients': clients, 'windows': windows, 'applied': applied,
    }, ensure_ascii=False, indent=2)


if __name__ == '__main__':
    unittest.main()
