"""Indivisible approval groups and data-domain sign-offs.

A proposal is split centrally into the smallest approval groups that an
application's invocation contract allows. Permissions bound by a
"must be together" contract land in one group; every other permission is its
own group. A group advances only when every data domain it touches has signed,
so a protocol that cannot tolerate half-effective power can never be tried
partially.
"""

from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING

from .inventory import Inventory, Permission

if TYPE_CHECKING:
    from .proposal import Contract, Increment


class GroupState(str, Enum):
    READY = 'ready'          # every touched domain has signed
    WAITING = 'waiting'      # at least one domain sign-off is missing
    BLOCKED = 'blocked'      # a touched domain withdrew its sign-off


@dataclass(frozen=True)
class ApprovalGroup:
    group_id: str
    service: str
    owner: str
    permissions: tuple[Permission, ...]
    scopes: tuple[str, ...]
    indivisible: bool

    def touches(self, scope: str) -> bool:
        return scope in self.scopes


def build_groups(increments: 'tuple[Increment, ...] | list[Increment]',
                 contracts: 'tuple[Contract, ...]' = (),
                 candidate: Inventory | None = None) -> tuple[ApprovalGroup, ...]:
    grants = [item for item in increments if item.kind == 'grant']
    by_service: dict[str, list[Increment]] = {}
    for item in grants:
        by_service.setdefault(item.service, []).append(item)

    groups: list[ApprovalGroup] = []
    for service in sorted(by_service):
        items = by_service[service]
        owner = items[0].owner
        perms = [item.permission for item in items]
        index = {permission: i for i, permission in enumerate(perms)}

        parent = list(range(len(perms)))

        def find(i: int) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        def union(a: Permission, b: Permission) -> None:
            parent[find(index[a])] = find(index[b])

        bound: set[Permission] = set()
        for contract in contracts:
            if contract.service != service:
                continue
            unknown = set(contract.permissions) - set(perms)
            if unknown:
                names = ', '.join(f'{p.scope}:{p.operation}' for p in sorted(unknown))
                raise ValueError(
                    f'contract for {service} binds permissions absent from its increments: {names}'
                )
            head = contract.permissions[0]
            for permission in contract.permissions[1:]:
                union(head, permission)
            bound.update(contract.permissions)

        buckets: dict[int, list[Permission]] = {}
        for permission in perms:
            buckets.setdefault(find(index[permission]), []).append(permission)

        for ordinal, members in enumerate(buckets.values(), start=1):
            members = tuple(sorted(members, key=lambda p: (p.scope, p.operation)))
            scopes = tuple(sorted({permission.scope for permission in members}))
            groups.append(ApprovalGroup(
                group_id=f'{service}-g{ordinal}',
                service=service,
                owner=owner,
                permissions=members,
                scopes=scopes,
                indivisible=any(permission in bound for permission in members),
            ))
    return tuple(groups)


class SignOffLedger:
    """Registrar's record of data-domain attestations, including withdrawals."""

    def __init__(self, signed: dict[str, str] | None = None,
                 withdrawn: dict[str, str] | None = None):
        self._signed: dict[str, str] = dict(signed or {})
        self._withdrawn: dict[str, str] = dict(withdrawn or {})

    def status(self, scope: str) -> GroupState:
        if scope in self._withdrawn:
            return GroupState.BLOCKED
        if scope in self._signed:
            return GroupState.READY
        return GroupState.WAITING

    def state(self, group: ApprovalGroup) -> GroupState:
        states = {self.status(scope) for scope in group.scopes}
        if GroupState.BLOCKED in states:
            return GroupState.BLOCKED
        if GroupState.WAITING in states:
            return GroupState.WAITING
        return GroupState.READY

    def missing(self, group: ApprovalGroup) -> tuple[str, ...]:
        return tuple(sorted(scope for scope in group.scopes
                            if self.status(scope) == GroupState.WAITING))

    def withdrawn_from(self, group: ApprovalGroup) -> tuple[str, ...]:
        return tuple(sorted(scope for scope in group.scopes
                            if self.status(scope) == GroupState.BLOCKED))

    def sign(self, scope: str, note: str) -> None:
        self._withdrawn.pop(scope, None)
        self._signed[scope] = note

    def withdraw(self, scope: str, note: str) -> None:
        # A withdrawal supersedes any earlier attestation.
        self._signed.pop(scope, None)
        self._withdrawn[scope] = note

    def as_dict(self) -> dict:
        return {'signed': dict(self._signed), 'withdrawn': dict(self._withdrawn)}
