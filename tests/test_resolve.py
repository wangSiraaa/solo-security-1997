"""Tests for graph resolution and the edge-vs-effective-power distinction."""

import unittest

from grantmap.inventory import Inventory, Permission, Role, Service
from grantmap.resolve import effective, effective_all


def graph() -> Inventory:
    return Inventory(
        revision='t1',
        services={
            'svc': Service('svc', 'team-a', ('entry',)),
        },
        roles={
            'entry': Role('entry', ('mid',), (Permission('events', 'send'),)),
            'mid': Role('mid', ('leaf',), (Permission('alpha', 'read'),)),
            'leaf': Role('leaf', (), (Permission('alpha', 'read'), Permission('beta', 'read'))),
        },
    )


class ResolveTests(unittest.TestCase):
    def test_dedupes_two_paths_to_one_permission_and_lists_sources(self):
        result = effective(graph(), 'svc')
        self.assertEqual(result[Permission('alpha', 'read')], ('leaf', 'mid'))
        self.assertEqual(result[Permission('events', 'send')], ('entry',))
        self.assertEqual(result[Permission('beta', 'read')], ('leaf',))

    def test_effective_all_resolves_every_service(self):
        inventory = graph()
        self.assertEqual(set(effective_all(inventory)), {'svc'})

    def test_role_cycle_is_an_error(self):
        inventory = Inventory(
            revision='t2',
            services={'svc': Service('svc', 'team-a', ('a',))},
            roles={
                'a': Role('a', ('b',), ()),
                'b': Role('b', ('a',), ()),
            },
        )
        with self.assertRaisesRegex(ValueError, 'role recursion'):
            effective(inventory, 'svc')


if __name__ == '__main__':
    unittest.main()
