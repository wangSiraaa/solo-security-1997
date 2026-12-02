"""File-based replay of a release-post situation for read-only CLI queries.

The walkthrough keeps the live situation in memory; this module rebuilds the
same situation from plain JSON files so ``boundary`` and ``plan`` can be
inspected without rerunning the deployment.

Two things are reconstructed separately:

* recorded *facts* (applied groups, issued slots, frozen static packages) are
  rebuilt directly because a window that has since closed does not take away a
  package that was replaced while it was open;
* the *gates* for new applications are still evaluated live from the current
  ledger and windows in ``ReleasePost.plan`` and ``apply``.
"""

from pathlib import Path
import json

from .approvals import SignOffLedger
from .clients import Client, ClientKind, Registry, Window
from .inventory import Permission, load, load_dict
from .proposal import load_proposal
from .release import ReleasePost, _Package


def build_post(base_path: Path, proposal_path: Path, state_path: Path) -> ReleasePost:
    live = load(base_path)
    review = load_proposal(live, proposal_path)
    candidate = load_dict(json.loads(proposal_path.read_text(encoding='utf-8'))['candidate'])
    state = json.loads(state_path.read_text(encoding='utf-8'))

    ledger = SignOffLedger(
        signed=state.get('signoffs', {}).get('signed', {}),
        withdrawn=state.get('signoffs', {}).get('withdrawn', {}),
    )
    clients = [
        Client(
            client_id=item['id'],
            kind=ClientKind(item['kind']),
            service=item['service'],
            site=item['site'],
            present=item.get('present', True),
            group_enforcement=item.get('group_enforcement', True),
        )
        for item in state.get('clients', [])
    ]
    windows = [Window(site=item['site'], open_now=item['open_now'])
               for item in state.get('windows', [])]
    registry = Registry(clients, windows)
    post = ReleasePost(live, review, candidate, ledger, registry)

    for record in state.get('applied', []):
        client = registry.get(record['client'])
        group = post._group(record['group'])
        if client.kind is ClientKind.STANDARD:
            post._apply_standard(client, group)
        elif client.kind is ClientKind.OVERLAY:
            registry.issue_slot(client, record['group'])
        else:
            post._packages[client.client_id] = _Package(
                revision=record.get('package_revision', f'static-{client.site}'),
                permissions={
                    Permission(item['scope'], item['operation']): tuple(item['sources'])
                    for item in record.get('package', [])
                },
            )
        post.applied_groups.add(record['group'])
    return post
