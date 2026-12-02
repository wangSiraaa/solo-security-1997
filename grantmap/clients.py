"""Clients that actually call, release windows, and overlay slots.

Three channels exist:

* ``standard``        - an ordinary service at the one live entry; its roles are
                        merged into the live graph when a group is applied.
* ``overlay``         - a new terminal with its own slot. Slots are handed out
                        one terminal at a time, so terminals connecting later do
                        not hold up a peer whose scope is already prepared.
* ``static``          - an old machine that only reads the frozen static
                        package. It cannot take an overlay, and the package is
                        shared by the shift, so it can only be replaced as one
                        whole bundle while that site's window is open.
"""

from dataclasses import dataclass
from enum import Enum


class ClientKind(str, Enum):
    STANDARD = 'standard'
    OVERLAY = 'overlay'
    STATIC = 'static'


@dataclass(frozen=True)
class Client:
    client_id: str
    kind: ClientKind
    service: str
    site: str
    present: bool = True          # actually checked in with the release post
    group_enforcement: bool = True  # engineering boundary for indivisible calls


@dataclass(frozen=True)
class Window:
    site: str
    open_now: bool


class Registry:
    def __init__(self, clients: list[Client], windows: list[Window] | None = None):
        self._clients = {client.client_id: client for client in clients}
        if len(self._clients) != len(clients):
            raise ValueError('duplicate client id')
        self._windows = {window.site: window.open_now for window in (windows or [])}
        self._slots: dict[str, list[str]] = {}  # client_id -> issued group ids

    def get(self, client_id: str) -> Client:
        return self._clients[client_id]

    def window_open(self, site: str) -> bool:
        return self._windows.get(site, False)

    def open_window(self, site: str) -> None:
        self._windows[site] = True

    def close_window(self, site: str) -> None:
        self._windows[site] = False

    def issued_slots(self, client_id: str) -> tuple[str, ...]:
        return tuple(self._slots.get(client_id, ()))

    def issue_slot(self, client: Client, group_id: str) -> None:
        if client.kind is not ClientKind.OVERLAY:
            raise ValueError(f'{client.client_id} has no overlay slot to issue')
        slots = self._slots.setdefault(client.client_id, [])
        if group_id not in slots:
            slots.append(group_id)

    def clients_for(self, service: str) -> tuple[Client, ...]:
        return tuple(c for c in self._clients.values() if c.service == service)
