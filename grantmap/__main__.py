"""Inspect a synthetic service-permission inventory and its change proposals."""

import argparse
import json
from dataclasses import asdict, is_dataclass
from enum import Enum
from pathlib import Path

from .inventory import load
from .proposal import load_proposal
from .resolve import effective
from .state import build_post


def _plain(value):
    if is_dataclass(value):
        return {key: _plain(item) for key, item in asdict(value).items()}
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('inventory', type=Path)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('services')
    inspect = sub.add_parser('effective')
    inspect.add_argument('service')

    review_cmd = sub.add_parser('review', help='diff two resolved inventories')
    review_cmd.add_argument('proposal', type=Path)

    groups_cmd = sub.add_parser('groups', help='show approval groups and sign-off state')
    groups_cmd.add_argument('proposal', type=Path)
    groups_cmd.add_argument('state', type=Path)

    plan_cmd = sub.add_parser('plan', help='release plan per registered client')
    plan_cmd.add_argument('proposal', type=Path)
    plan_cmd.add_argument('state', type=Path)

    boundary_cmd = sub.add_parser('boundary', help='effective permissions one client really holds')
    boundary_cmd.add_argument('proposal', type=Path)
    boundary_cmd.add_argument('state', type=Path)
    boundary_cmd.add_argument('client')

    options = parser.parse_args()
    try:
        inventory = load(options.inventory)
        if options.action == 'services':
            result = [
                {'name': service.name, 'owner': service.owner, 'roles': list(service.roles)}
                for service in sorted(inventory.services.values(), key=lambda item: item.name)
            ]
        elif options.action == 'effective':
            permissions = effective(inventory, options.service)
            result = [
                {'scope': perm.scope, 'operation': perm.operation,
                 'defining_roles': permissions[perm]}
                for perm in sorted(permissions, key=lambda p: (p.scope, p.operation))
            ]
        elif options.action == 'review':
            review = load_proposal(inventory, options.proposal)
            result = _plain(review)
        elif options.action in ('groups', 'plan', 'boundary'):
            post = build_post(options.inventory, options.proposal, options.state)
            if options.action == 'groups':
                result = [
                    {
                        'group_id': group.group_id,
                        'service': group.service,
                        'owner': group.owner,
                        'indivisible': group.indivisible,
                        'scopes': list(group.scopes),
                        'permissions': [
                            {'scope': p.scope, 'operation': p.operation}
                            for p in group.permissions
                        ],
                        'state': post.ledger.state(group).value,
                        'missing': list(post.ledger.missing(group)),
                        'withdrawn': list(post.ledger.withdrawn_from(group)),
                    }
                    for group in post.review.groups
                ]
            elif options.action == 'plan':
                result = [_plain(line) for line in post.plan()]
            else:
                boundary = post.boundary(options.client)
                result = [
                    {'scope': perm.scope, 'operation': perm.operation, 'sources': list(why)}
                    for perm, why in sorted(boundary.items(), key=lambda kv: (kv[0].scope, kv[0].operation))
                ]
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(2, f'{error}\n')
    print(json.dumps({'revision': inventory.revision, 'result': result},
                     ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
