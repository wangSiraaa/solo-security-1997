"""Proposal desk: compare two *resolved* inventories, never raw edges.

A service can reach one permission through two different role edges. Adding or
removing an edge therefore need not change the service's real effective power.
The review below diffs the resolution output of the base and candidate
inventories so the release post sees only real grant升降 plus the identities
and data domains that an increment touches.
"""

from dataclasses import dataclass
from pathlib import Path
import json

from .approvals import ApprovalGroup, build_groups
from .inventory import Inventory, Permission, load, load_dict
from .resolve import effective_all


@dataclass(frozen=True)
class Increment:
    """One real effective change for one service."""

    service: str
    owner: str
    permission: Permission
    kind: str  # "grant" or "revoke"
    base_sources: tuple[str, ...]
    candidate_sources: tuple[str, ...]

    @property
    def scope(self) -> str:
        return self.permission.scope


@dataclass(frozen=True)
class CanceledLine:
    """A service whose edges changed while its effective permissions did not.

    The new edge only covers a permission the service already held, so the new
    application must be cancelled: there is nothing to approve.
    """

    service: str
    owner: str
    reason: str


@dataclass(frozen=True)
class Contract:
    """Permissions named in one original application that must stay indivisible."""

    service: str
    permissions: tuple[Permission, ...]


@dataclass(frozen=True)
class Review:
    proposal_id: str
    base_revision: str
    candidate_revision: str
    increments: tuple[Increment, ...]
    canceled: tuple[CanceledLine, ...]
    groups: tuple[ApprovalGroup, ...]
    contracts: tuple[Contract, ...]

    def groups_for(self, service: str) -> tuple[ApprovalGroup, ...]:
        return tuple(group for group in self.groups if group.service == service)


def _contracts(raw: list, candidate: Inventory) -> tuple[Contract, ...]:
    contracts: list[Contract] = []
    for entry in raw:
        service = entry['service']
        if service not in candidate.services:
            raise ValueError(f'contract for unknown service: {service}')
        permissions = tuple(
            Permission(item['scope'], item['operation']) for item in entry['permissions']
        )
        if len(permissions) < 2:
            raise ValueError(f'contract for {service} must bind at least two permissions')
        if len(set(permissions)) != len(permissions):
            raise ValueError(f'contract for {service} repeats a permission')
        contracts.append(Contract(service, tuple(dict.fromkeys(permissions))))
    return tuple(contracts)


def review(base: Inventory, candidate: Inventory,
           contracts: tuple[Contract, ...] = (),
           proposal_id: str = 'proposal') -> Review:
    removed = set(base.services) - set(candidate.services)
    if removed:
        raise ValueError(f'proposal may not remove existing services: {", ".join(sorted(removed))}')
    # New services may be introduced (a new terminal or a static machine gets an
    # identity); every existing service must still be resolvable for the diff.

    old = effective_all(base)
    new = effective_all(candidate)
    increments: list[Increment] = []
    canceled: list[CanceledLine] = []

    for name in sorted(candidate.services):
        before, after = old.get(name, {}), new[name]
        owner = candidate.services[name].owner
        before_perms, after_perms = set(before), set(after)
        for permission in sorted(after_perms - before_perms, key=lambda p: (p.scope, p.operation)):
            increments.append(Increment(
                service=name, owner=owner, permission=permission, kind='grant',
                base_sources=(), candidate_sources=after[permission],
            ))
        for permission in sorted(before_perms - after_perms, key=lambda p: (p.scope, p.operation)):
            increments.append(Increment(
                service=name, owner=owner, permission=permission, kind='revoke',
                base_sources=before[permission], candidate_sources=(),
            ))
        # Edges moved but the resolved permission set is identical: no new power.
        if not before_perms.symmetric_difference(after_perms) and before != after:
            canceled.append(CanceledLine(
                service=name, owner=owner,
                reason='new edge only covers an existing effective permission',
            ))

    groups = build_groups(increments, contracts, candidate)
    return Review(
        proposal_id=proposal_id,
        base_revision=base.revision,
        candidate_revision=candidate.revision,
        increments=tuple(increments),
        canceled=tuple(canceled),
        groups=groups,
        contracts=contracts,
    )


def load_proposal(base: Inventory, path: Path) -> Review:
    raw = json.loads(path.read_text(encoding='utf-8'))
    if raw.get('base_revision') != base.revision:
        raise ValueError(
            f"proposal {raw.get('proposal_id')} targets {raw.get('base_revision')}, "
            f'live inventory is {base.revision}'
        )
    candidate = load_dict(raw['candidate'])
    contracts = _contracts(raw.get('contracts', []), candidate)
    return review(base, candidate, contracts, raw['proposal_id'])
