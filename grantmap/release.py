"""Release post: only approved increments become usable power.

Nothing here trusts a proposal. A group must be ready under the sign-off
ledger, the client must actually be registered and present, and the channel
rules must be honoured:

* standard services gain the merged role once, at the one live entry;
* overlay terminals receive one slot per group, independently per terminal;
* static machines get one whole-package replacement, only while their site's
  window is open, and only when every group for that service is complete.

Registrar endorsements can approve a small group internally but never let a
static-package reader see new content early. A sign-off withdrawal blocks all
three channels.
"""

from dataclasses import dataclass

from .approvals import ApprovalGroup, GroupState, SignOffLedger
from .clients import Client, ClientKind, Registry
from .inventory import Inventory, Permission, Role, Service
from .proposal import Review


class ReleaseRefused(Exception):
    """Raised when an application cannot lawfully proceed."""


@dataclass
class TrialRecord:
    client_id: str
    service: str
    permission: Permission
    allowed: bool
    reason: str


@dataclass
class PlanLine:
    client_id: str
    kind: ClientKind
    service: str
    site: str
    group_id: str
    state: GroupState
    action: str
    blockers: tuple[str, ...]


@dataclass
class _Package:
    revision: str
    permissions: dict[Permission, tuple[str, ...]]


class ReleasePost:
    def __init__(self, live: Inventory, review: Review, candidate: Inventory,
                 ledger: SignOffLedger, registry: Registry):
        self.live = live
        self.review = review
        self.candidate = candidate
        self.ledger = ledger
        self.registry = registry
        self.applied_groups: set[str] = set()
        self.applications: dict[str, str] = {}  # group_id -> client_id
        self.trials: list[TrialRecord] = []
        self.endorsements: set[str] = set()
        self._endorsement_note: dict[str, str] = {}
        self._packages: dict[str, _Package] = {}

    # -- gate checks -------------------------------------------------------

    def _gate(self, client: Client, group: ApprovalGroup) -> tuple[str, ...]:
        blockers: list[str] = []
        state = self.ledger.state(group)
        if state is GroupState.BLOCKED:
            blockers.append(
                f'sign-off withdrawn: {", ".join(self.ledger.withdrawn_from(group))}'
            )
        elif state is GroupState.WAITING:
            blockers.append(
                f'awaiting domain sign-off: {", ".join(self.ledger.missing(group))}'
            )
        if not client.present:
            blockers.append('client has not checked in')
        if group.indivisible and not client.group_enforcement:
            blockers.append('client lacks group enablement boundary for indivisible contract')
        return tuple(blockers)

    def endorse(self, group_id: str, note: str) -> None:
        """Registrar's internal approval. It never opens a static window."""
        self._group(group_id)
        self.endorsements.add(group_id)
        self._endorsement_note[group_id] = note

    def _group(self, group_id: str) -> ApprovalGroup:
        for group in self.review.groups:
            if group.group_id == group_id:
                return group
        raise ReleaseRefused(f'unknown group: {group_id}')

    # -- planning ----------------------------------------------------------

    def plan(self) -> list[PlanLine]:
        lines: list[PlanLine] = []
        for group in self.review.groups:
            state = self.ledger.state(group)
            for client in self.registry.clients_for(group.service):
                blockers = list(self._gate(client, group))
                if client.kind is ClientKind.STATIC:
                    if not self.registry.window_open(client.site):
                        blockers.append(f'static window at {client.site} is closed')
                    incomplete = [
                        other.group_id for other in self.review.groups_for(group.service)
                        if self.ledger.state(other) is not GroupState.READY
                    ]
                    if incomplete:
                        blockers.append(
                            'whole-package update waits for complete set: '
                            + ', '.join(incomplete)
                        )
                action = {
                    ClientKind.STANDARD: 'merge role at live entry',
                    ClientKind.OVERLAY: 'issue overlay slot',
                    ClientKind.STATIC: 'replace whole static package',
                }[client.kind]
                lines.append(PlanLine(
                    client_id=client.client_id, kind=client.kind, service=group.service,
                    site=client.site, group_id=group.group_id, state=state,
                    action=action, blockers=tuple(blockers),
                ))
        return lines

    # -- application -------------------------------------------------------

    def apply(self, client_id: str, group_id: str) -> str:
        client = self.registry.get(client_id)
        group = self._group(group_id)
        if group.service != client.service:
            raise ReleaseRefused(f'{group_id} belongs to {group.service}, not {client.service}')
        if client.kind is ClientKind.STATIC and not self.registry.window_open(client.site):
            raise ReleaseRefused(
                f'static window at {client.site} is closed; shared package cannot be replaced'
            )
        blockers = self._gate(client, group)
        if blockers:
            raise ReleaseRefused(f'{client_id} blocked: {"; ".join(blockers)}')
        if group_id in self.applied_groups:
            raise ReleaseRefused(f'{group_id} already applied')

        if client.kind is ClientKind.STANDARD:
            self._apply_standard(client, group)
        elif client.kind is ClientKind.OVERLAY:
            self.registry.issue_slot(client, group_id)
        else:
            self._apply_static(client, group)

        self.applied_groups.add(group_id)
        self.applications[group_id] = client_id
        return f'{group_id} applied to {client_id}'

    def _apply_standard(self, client: Client, group: ApprovalGroup) -> None:
        service = self.candidate.services[group.service]
        roles = {role.name: role for role in self.live.roles.values()}
        services = dict(self.live.services)
        for name in service.roles:
            candidate_role = self.candidate.roles[name]
            roles[name] = Role(
                name,
                candidate_role.includes,
                tuple(sorted(set(candidate_role.permissions)
                             | set(roles.get(name, Role(name, (), ())).permissions))),
            )
        services[group.service] = Service(service.name, service.owner, tuple(service.roles))
        self.live = Inventory(self.live.revision + f'+{group.group_id}', services, roles)

    def _apply_static(self, client: Client, group: ApprovalGroup) -> None:
        if not self.registry.window_open(client.site):
            raise ReleaseRefused(
                f'static window at {client.site} is closed; shared package cannot be replaced'
            )
        pending = [
            other.group_id for other in self.review.groups_for(group.service)
            if self.ledger.state(other) is not GroupState.READY
        ]
        if pending:
            raise ReleaseRefused(
                'static package is indivisible; groups not fully approved: '
                + ', '.join(pending)
            )
        package_permissions: dict[Permission, tuple[str, ...]] = {}
        for other in self.review.groups_for(group.service):
            package_permissions.update({
                permission: tuple(sorted(
                    self.candidate.roles[name].name
                    for name in self.candidate.services[group.service].roles
                    if permission in self.candidate.roles[name].permissions
                )) or ('package',)
                for permission in other.permissions
            })
        self._packages[client.client_id] = _Package(
            revision=f'static-{client.site}-{group.service}',
            permissions=package_permissions,
        )

    # -- trial and boundary -----------------------------------------------

    def trial(self, client_id: str, permission: Permission) -> TrialRecord:
        client = self.registry.get(client_id)
        allowed = permission in self.boundary(client_id)
        if allowed:
            reason = 'effective through an applied approval'
        else:
            reason = 'no applied group grants this permission; a proposal is not an approval'
        record = TrialRecord(client.client_id, client.service, permission, allowed, reason)
        self.trials.append(record)
        return record

    def boundary(self, client_id: str) -> dict[Permission, tuple[str, ...]]:
        """Effective permissions this client can actually use right now."""
        client = self.registry.get(client_id)
        if client.kind is ClientKind.STANDARD:
            from .resolve import effective
            return effective(self.live, client.service)

        if client.kind is ClientKind.OVERLAY:
            result: dict[Permission, tuple[str, ...]] = {}
            for group in self.review.groups_for(client.service):
                if group.group_id in self.registry.issued_slots(client.client_id):
                    for permission in group.permissions:
                        result[permission] = (f'overlay-slot:{group.group_id}',)
            return result

        package = self._packages.get(client_id)
        if package is None:
            return {}
        return dict(package.permissions)

    def waiting_on(self, client_id: str) -> dict[str, tuple[str, ...]]:
        """Capabilities still open for this client, keyed by the group that holds them.

        A contract is only reported as "waiting" when the client already holds at
        least one piece of the same original application; an unsigned group a
        client never started is a refusal, not a wait.
        """
        client = self.registry.get(client_id)
        waiting: dict[str, tuple[str, ...]] = {}
        issued = set(self.registry.issued_slots(client_id))
        if client.kind is not ClientKind.OVERLAY or not issued:
            return waiting
        for group in self.review.groups_for(client.service):
            if group.group_id in issued:
                continue
            names = tuple(f'{p.scope}:{p.operation}' for p in group.permissions)
            waiting[group.group_id] = names
        return waiting
