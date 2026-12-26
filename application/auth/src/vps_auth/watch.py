# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Signs of an attack: what happens too often, for one account, one network, or everybody.

Only counts, in the memory of the process: a request pays for no database, and a restart
forgets them. The limits, that are in PostgreSQL, do not depend on them. An attack is a state,
that begins and ends by itself. What it changes is written by the background thread.
"""

import threading
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass, field

# For one sign. The oldest one that is not an attack leaves: who comes from thousands of
# networks to push the others out is seen by the counts of everybody.
MOST_KEYS = 2000
# States that wait for the background thread.
MOST_CHANGES = 1000


@dataclass(frozen=True)
class Sign:
    name: str
    # Seconds.
    lasts: float
    # How many times in that time.
    times: int = 0
    # From how many different networks, or on how many different accounts.
    different: int = 0
    # How many times are enough, whatever the number of networks. More than one address may do.
    anyway: int = 0
    # Where the owner of the service chooses the number of times.
    setting: str = ""
    # Whether its changes are written, and it is measured.
    written: bool = True


QUARTER, HOUR = 900.0, 3600.0
# One address has 40 tries in an hour on one account, and one /48 has 80.
ANYWAY = 60
# Wrong passwords on one account, from many networks. Of an address without an account too:
# else the limits would say which ones have one.
ACCOUNT_GUESSED = Sign("account-guessed", HOUR, 20, 5, ANYWAY)
# The same for the address that is typed. An account has several: only the first sign says so.
ADDRESS_GUESSED = Sign("address-guessed", HOUR, 20, 5, ANYWAY, written=False)
# Wrong passwords of one network, on many accounts: a list that was stolen elsewhere.
LIST_TRIED = Sign("list-tried", QUARTER, 10, 10)
# The same from everywhere.
SIGN_INS = Sign("wrong-sign-ins", QUARTER, setting="wrong_sign_ins")
# Wrong codes after the right password, in a browser that is not known.
PASSWORD_KNOWN = Sign("password-known", HOUR, 5)
EMAILS = Sign("many-emails", HOUR, setting="emails")
DEVICES = Sign("many-device-codes", HOUR, setting="device_codes")
CLIENTS = Sign("client-errors", QUARTER, setting="client_errors")
REUSED = Sign("tokens-reused", HOUR, 5)
# Requests that found no place, and counts that PostgreSQL took too long to write.
CROWD = Sign("crowd", 60.0, 100)
SLOW_DATABASE = Sign("slow-database", 60.0, 10)
SIGNS = (
    *(ACCOUNT_GUESSED, ADDRESS_GUESSED, LIST_TRIED, SIGN_INS, PASSWORD_KNOWN, EMAILS),
    *(DEVICES, CLIENTS, REUSED, CROWD, SLOW_DATABASE),
)


@dataclass(frozen=True)
class Change:
    """An attack that began, or ended."""

    sign: Sign
    began: bool
    account: str | None
    address: str | None


@dataclass
class Seen:
    """What was counted for one key, in this period and in the one before."""

    since: float
    # What the audit log says of it.
    account: str | None = None
    address: str | None = None
    times: int = 0
    before: int = 0
    others: set[int] = field(default_factory=set)
    others_before: set[int] = field(default_factory=set)
    attack: bool = False

    def turn(self, sign: Sign, now: float) -> None:
        if now - self.since < sign.lasts:
            return
        late = now - self.since >= 2 * sign.lasts
        self.before = 0 if late else self.times
        self.others_before = set() if late else self.others
        self.times, self.others, self.since = 0, set(), now

    def reaches(self, sign: Sign, times: int, now: float, part: float = 1) -> bool:
        """The period before counts for what is left of it: there is no edge to wait for."""
        left = max(0.0, 1 - (now - self.since) / sign.lasts)
        others = len(self.others | self.others_before) if left else len(self.others)
        count = self.times + self.before * left
        if sign.anyway and count >= sign.anyway * part:
            return True
        return count >= times * part and others >= sign.different * part


class Watch:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.seen: dict[str, OrderedDict[str, Seen]] = {
            sign.name: OrderedDict() for sign in SIGNS
        }
        self.changes: deque[Change] = deque(maxlen=MOST_CHANGES)

    def saw(
        self,
        sign: Sign,
        times: int,
        now: float,
        key: str = "",
        other: str = "",
        account: str | None = None,
        address: str | None = None,
    ) -> None:
        """times: how many of them are an attack. other: the network, or the account."""
        with self.lock:
            keys = self.seen[sign.name]
            if key not in keys and len(keys) >= MOST_KEYS:
                self.make_room(sign, keys)
            found = keys.setdefault(key, Seen(now, account, address))
            found.turn(sign, now)
            found.times += 1
            # No more than what is asked: one attack does not fill the memory.
            if other and len(found.others) < sign.different:
                found.others.add(hash(other))
            if not found.attack and found.reaches(sign, times, now):
                found.attack = True
                self.change(sign, True, found)

    def make_room(self, sign: Sign, keys: OrderedDict[str, Seen]) -> None:
        quiet = (key for key, seen in keys.items() if not seen.attack)
        gone = keys.pop(next(quiet, next(iter(keys))))
        if gone.attack:
            self.change(sign, False, gone)

    def change(self, sign: Sign, began: bool, seen: Seen) -> None:
        if sign.written:
            self.changes.append(Change(sign, began, seen.account, seen.address))

    def attacked(self, sign: Sign, key: str = "") -> bool:
        with self.lock:
            found = self.seen[sign.name].get(key)
            return found is not None and found.attack

    def sweep(self, times: Callable[[Sign], int], now: float) -> None:
        """Ends what is over, and forgets what says nothing."""
        with self.lock:
            for sign in SIGNS:
                keys = self.seen[sign.name]
                for key, found in list(keys.items()):
                    found.turn(sign, now)
                    if found.attack and not found.reaches(sign, times(sign), now, 0.5):
                        found.attack = False
                        self.change(sign, False, found)
                    if not (found.attack or found.times or found.before):
                        del keys[key]

    def attacks(self, sign: Sign) -> int:
        with self.lock:
            return sum(found.attack for found in self.seen[sign.name].values())
