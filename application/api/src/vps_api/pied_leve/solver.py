# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Covers shifts again with the smallest change of the plan.

A move gives a shift to somebody, and takes back what they cannot do any more: that opens
another place, which another move fills. The search goes through these chains, depth first, and
gives up a branch that cannot beat the best plan found. The best plan is the first one by:

1. the places under the minimum of their post, 2. the free places, 3. the people whose shifts
change, 4. the inconvenience (see `Search.inconvenience`).

It is the same for the same event: it counts the volunteers that it looks at, not the seconds,
and stops at a budget. When it looked at every chain before that, the three first criteria are
proven: nobody can disturb fewer people.
"""

from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass, replace
from heapq import nsmallest
from itertools import chain, combinations, product

from vps_api.pied_leve.plan import (
    Board,
    Person,
    Plan,
    Shift,
    day_minutes,
    obstacles,
    order,
    staff,
    violations,
)

# Volunteers and plans looked at. Often much less is enough: past it, some seconds.
BUDGET = 160_000
MAX_FIRST = 200_000
# For each shift that nobody can take just so, and for all of them.
FILL_BUDGET, FILL_TOTAL = 1_200, 300_000
# The open shifts that a step of the search compares: enough to start with the right one.
IN_SIGHT = 12
# A plan may disturb as many people as there are places to fill, and that many more.
MAX_MORE_PEOPLE = 3
MAX_TO_CALL = 8
# How far it looks when somebody has too many hours, or when friends need more room. An
# ordinary event stays under; past that, a plan is not proven any more.
MAX_DROPS, MAX_SHIFTS_A_DAY, MAX_CHOICES = 3, 8, 60

Cost = tuple[int, int, int, int]


class OutOfBudget(Exception):
    pass


@dataclass(frozen=True)
class Repair:
    """A plan, and what it costs. `proven`: no plan does better on the three first criteria."""

    plan: Plan
    under_minimum: int
    missing: int
    changed: tuple[str, ...]
    inconvenience: int
    proven: bool
    # The free places before.
    to_fill: int = 0

    @property
    def cost(self) -> Cost:
        people = len(self.changed)
        return self.under_minimum, self.missing, people, self.inconvenience


@dataclass(frozen=True)
class Move:
    """People who take a shift, and everything that is taken back for that."""

    people: tuple[Person, ...]
    shift: Shift
    lost: tuple[tuple[str, str], ...]


class Search:
    """Fills the targets. What starts before `since` is not taken from anybody."""

    def __init__(
        self,
        board: Board,
        targets: Iterable[str],
        since: int | None = None,
        excluded: Collection[str] = (),
        budget: int = BUDGET,
    ) -> None:
        self.board = board
        self.base = board.plan
        self.targets = frozenset(targets)
        self.since = since
        self.budget = budget
        self.spent = 0
        self.cut = False
        self.plan = {person: set(shifts) for person, shifts in self.base.items()}
        self.staff = staff(self.base)
        self.level: dict[str, int] = {}
        self.floor: dict[str, int] = {}
        # No shift is emptied under that to fill another one.
        self.lowest: dict[str, int] = {}
        for shift in board.shifts.values():
            now = self.staff.setdefault(shift.id, 0)
            # The targets are to fill. The others keep what they have, short as it may be.
            kept = shift.needed if shift.id in self.targets else now
            self.level[shift.id] = min(shift.needed, kept)
            self.floor[shift.id] = min(shift.minimum, self.level[shift.id])
            self.lowest[shift.id] = min(shift.minimum, now)
        self.open = {one for one in self.targets if self.staff[one] < self.level[one]}
        self.to_fill = sum(self.level[one] - self.staff[one] for one in self.open)
        self.max_changed = self.to_fill + MAX_MORE_PEOPLE
        self.left: set[str] = set()
        self.added: set[tuple[str, str]] = set()
        self.removed: set[tuple[str, str]] = set()
        # What does not change during the search, computed when it is needed.
        self._able: dict[tuple[str, str], bool] = {}
        self._apart: dict[tuple[str, str], bool] = {}
        self.units = self._units(excluded)
        loads = [self._minutes(shifts) for shifts in self.base.values()]
        self.average = sum(loads) // max(1, len(loads))
        self.best: Cost = self._cost()
        self.best_plan: Plan = self.base

    def _units(self, excluded: Collection[str]) -> list[tuple[Person, ...]]:
        """Who moves as one: a person alone, or friends. In the order of the names.

        Friends who are already apart are left alone: moving one would part them more.
        """
        units: list[tuple[Person, ...]] = []
        for person in self.board.people.values():
            if person.circle not in self.board.circles:
                units.append((person,))
        for friends in self.board.circles.values():
            shifts = {one for friend in friends for one in self.base[friend.id]}
            if all(
                one in self.base[friend.id]
                or not friend.is_free(self.board.shifts[one])
                for one in shifts
                for friend in friends
            ):
                units.append(friends)
        units = [
            tuple(sorted(unit, key=lambda one: (one.name, one.id)))
            for unit in units
            if not any(one.id in excluded for one in unit)
        ]
        return sorted(units, key=lambda unit: (unit[0].name, unit[0].id))

    def _minutes(self, shifts: Iterable[str]) -> int:
        return sum(self.board.shifts[one].length for one in shifts)

    # What a plan costs.

    def changed(self) -> set[str]:
        return {person for person, _ in self.added | self.removed}

    def inconvenience(self, person: Person) -> int:
        """What a change asks to somebody, in points: only used between equal plans.

        10 for each shift taken back; for each shift given, 40 when they had nothing that day
        and must come on purpose, 10 when they did not offer to help out, 5 when they wished
        for other posts; and 1 for each half-hour over the average of the volunteers.
        """
        before, after = self.base[person.id], self.plan[person.id]
        expected = {self.board.shifts[one].day for one in before}
        points = 10 * len(before - after)
        for one in after - before:
            shift = self.board.shifts[one]
            points += 0 if shift.day in expected else 40
            points += 0 if person.standby else 10
            points += 5 if person.wishes and shift.post not in person.wishes else 0
        return points + max(0, self._minutes(after) - self.average) // 30

    def _short(self, shifts: Iterable[str]) -> tuple[int, int]:
        under = missing = 0
        for one in shifts:
            under += max(0, self.floor[one] - self.staff[one])
            missing += max(0, self.level[one] - self.staff[one])
        return under, missing

    def _cost(self) -> Cost:
        """The one of the plan as it is, when nothing more is filled."""
        changed = self.changed()
        points = sum(self.inconvenience(self.board.people[one]) for one in changed)
        return *self._short(self.open | self.left), len(changed), points

    def _bound(self) -> tuple[int, int, int]:
        """What every plan that follows costs at least.

        The people newly placed at a same moment are all different, and so are the ones who
        will fill the places that are still open then.
        """
        people = len(self.changed())
        sight = self._in_sight()
        for name in sight:
            at = self.board.shifts[name].start
            count = sum(
                self.level[one] - self.staff[one]
                for one in sight
                if self.board.shifts[one].start <= at < self.board.shifts[one].end
            )
            count += len(
                {
                    person
                    for person, one in self.added
                    if self.board.shifts[one].start <= at < self.board.shifts[one].end
                }
            )
            people = max(people, count)
        return *self._short(self.left), people

    # The moves.

    def _is_able(self, person: Person, shift: Shift) -> bool:
        """Whether a person could take a shift if they had nothing else to do."""
        key = person.id, shift.id
        if key not in self._able:
            self._able[key] = (
                person.is_free(shift)
                and (not shift.skill or shift.skill in person.skills)
                and shift.post not in person.refuses
            )
        return self._able[key]

    def _are_apart(self, one: Shift, other: Shift) -> bool:
        """Whether the same person can do both."""
        key = one.id, other.id
        if key not in self._apart:
            self._apart[key] = self.board.rules.conflict(one, other) is None
        return self._apart[key]

    def _in_sight(self) -> list[str]:
        """The most urgent open shifts."""
        return nsmallest(IN_SIGHT, self.open, key=self._urgency)

    def _reach(self, person: Person, names: list[str]) -> int:
        """How many of some open shifts a person could take, with nothing taken back."""
        mine = [self.board.shifts[one] for one in self.plan[person.id]]
        reached = 0
        for name in names:
            shift = self.board.shifts[name]
            if (
                name not in self.plan[person.id]
                and self._is_able(person, shift)
                and all(self._are_apart(shift, one) for one in mine)
                and day_minutes([*mine, shift], shift.day) <= self.board.rules.day_limit
            ):
                mine.append(shift)
                reached += 1
        return reached

    def _may_drop(self, person: Person, shift: Shift) -> bool:
        started = self.since is not None and shift.start < self.since
        return not started and (person.id, shift.id) not in self.added

    def _drops(self, person: Person, shift: Shift) -> Iterator[frozenset[str]]:
        """The smallest sets of shifts to take back from a person, so that they can take one."""
        if not self._is_able(person, shift) or (person.id, shift.id) in self.removed:
            return
        own = [self.board.shifts[one] for one in self.plan[person.id]]
        against = [one for one in own if not self._are_apart(shift, one)]
        if not all(self._may_drop(person, one) for one in against):
            return
        first = frozenset(one.id for one in against)
        rest = [one for one in own if one.id not in first and one.day == shift.day]
        excess = day_minutes([*rest, shift], shift.day) - self.board.rules.day_limit
        if excess <= 0:
            yield first
            return
        others = sorted((one for one in rest if self._may_drop(person, one)), key=order)
        if len(others) > MAX_DROPS:
            self.cut = True
            others = others[:MAX_SHIFTS_A_DAY]
        found: list[set[str]] = []
        for size in range(1, min(MAX_DROPS, len(others)) + 1):
            for some in combinations(others, size):
                names = {one.id for one in some}
                if any(smaller <= names for smaller in found):
                    continue
                if sum(one.length for one in some) >= excess:
                    found.append(names)
                    yield first | names

    def _room(
        self, shift: Shift, count: int, unit: tuple[Person, ...]
    ) -> list[tuple[tuple[str, str], ...]]:
        """How to make room for some people on a shift.

        Two friends may need to take the place of somebody, who is then free for another post.
        """
        short = count - (self.level[shift.id] - self.staff[shift.id])
        if short <= 0:
            return [()]
        there = [
            tuple((one.id, shift.id) for one in other if shift.id in self.plan[one.id])
            for other in self.units
            if other is not unit
            and any(shift.id in self.plan[one.id] for one in other)
            and all(self._may_drop(one, shift) for one in other)
        ]
        found: list[tuple[tuple[str, str], ...]] = []
        if short > 2 and len(there) > 2:
            self.cut = True
        for size in range(1, min(2, short) + 1):
            for some in combinations(there, size):
                sizes = [len(one) for one in some]
                # The smallest ones only: nobody leaves without a need.
                if sum(sizes) >= short > sum(sizes) - min(sizes):
                    found.append(tuple(chain.from_iterable(some)))
        return self._some(found)

    def _some[T](self, choices: list[T]) -> list[T]:
        if len(choices) > MAX_CHOICES:
            self.cut = True
        return choices[:MAX_CHOICES]

    def _moves(self, shift: Shift, refine: bool) -> list[Move]:
        """Everybody who can take a shift, the least disturbed first."""
        changed = self.changed()
        found: list[tuple[tuple[int, int, int, int], int, Move]] = []
        sight = self._in_sight() if len(self.open) > 1 else []
        most = self.max_changed
        if self.best[:2] == (0, 0):
            most = min(most, self.best[2] - (not refine))
        for unit in self.units:
            # Somebody who has many shifts takes longer to look at.
            own = max(len(self.plan[one.id]) for one in unit)
            self.budget -= len(unit) * (1 + own * (1 + len(sight)) // 20)
            if self.budget < 0:
                raise OutOfBudget
            people = tuple(one for one in unit if one.is_free(shift))
            if not 0 < len(people) <= self.level[shift.id]:
                continue
            if any(shift.id in self.plan[one.id] for one in people):
                continue
            if len(changed | {one.id for one in people}) > most:
                continue
            choices: set[frozenset[str]] = {frozenset()}
            for one in people:
                more = list(self._drops(one, shift))
                every = {first | then for first in choices for then in more}
                choices = set(self._some(sorted(every, key=sorted)))
            if not choices:
                continue
            rooms = self._room(shift, len(people), unit)
            self.budget -= len(choices) * len(rooms) - 1
            # Whoever can take several of the places is worth being disturbed.
            reach = min(self._reach(one, sight) for one in people)
            for names, room in product(sorted(choices, key=sorted), rooms):
                given_up = [
                    (friend, self.board.shifts[one])
                    for one in sorted(names)
                    for friend in unit
                    if one in self.plan[friend.id]
                ]
                if not all(self._may_drop(friend, one) for friend, one in given_up):
                    continue
                lost = (*((friend.id, one.id) for friend, one in given_up), *room)
                move = Move(people, shift, lost)
                self._do(move)
                points = sum(self.inconvenience(one) for one in people)
                must_fill = sum(self.staff[one] < self.floor[one] for one in names)
                self._undo(move)
                news = len({one.id for one in unit} - changed) + len(room)
                rank = news + must_fill, -reach, len(lost), points
                found.append((rank, len(found), move))
        return [move for _, _, move in sorted(found, key=lambda one: one[:2])]

    def _do(self, move: Move) -> None:
        for person, shift in move.lost:
            self.plan[person].remove(shift)
            self.staff[shift] -= 1
            self.removed.add((person, shift))
        for one in move.people:
            self.plan[one.id].add(move.shift.id)
            self.added.add((one.id, move.shift.id))
        self.staff[move.shift.id] += len(move.people)

    def _undo(self, move: Move) -> None:
        for one in move.people:
            self.plan[one.id].remove(move.shift.id)
            self.added.remove((one.id, move.shift.id))
        self.staff[move.shift.id] -= len(move.people)
        for person, shift in move.lost:
            self.plan[person].add(shift)
            self.staff[shift] += 1
            self.removed.remove((person, shift))

    def seat(self) -> Plan | None:
        """Gives the only target to people who are free, when there are enough of them."""
        (name,) = self.targets
        self.budget = MAX_FIRST
        for move in self._moves(self.board.shifts[name], refine=True):
            room = self.level[name] - self.staff[name]
            if not move.lost and len(move.people) <= room:
                self._do(move)
        if self.staff[name] < self.level[name]:
            return None
        return {person: frozenset(shifts) for person, shifts in self.plan.items()}

    # The search.

    def run(self) -> Repair:
        """A first plan, then the fewest people, then the least inconvenience for as many."""
        total = self.budget
        # Enough to reach a first plan, however large the event is.
        first = max(total // 4, 4 * len(self.plan) * (self.to_fill + 2))
        first = min(first, MAX_FIRST)
        proven = self._explore(first, refine=False)
        if not proven and self.best[:2] == (0, 0):
            proven = self._deepen(total // 2)
        self._explore(total // 4, refine=True)
        under, missing, _, points = self.best
        changed = [one for one in self.base if self.base[one] != self.best_plan[one]]
        changed.sort(key=lambda one: (self.board.people[one].name, one))
        return Repair(
            self.best_plan,
            under,
            missing,
            tuple(changed),
            points,
            proven and not self.cut,
            self.to_fill,
        )

    def at_once(self) -> Repair:
        """The people who are free, even when there are not enough of them."""
        self.seat()
        under, missing, _, points = self._cost()
        plan = {person: frozenset(shifts) for person, shifts in self.plan.items()}
        changed = tuple(one for one in plan if plan[one] != self.base[one])
        return Repair(plan, under, missing, changed, points, False, self.to_fill)

    def _deepen(self, budget: int) -> bool:
        """Looks for a plan with one person, then two... It gets there when they are few."""
        most = self.max_changed
        for people in range(self._bound()[2], self.best[2]):
            self.max_changed = people
            whole = self._explore(budget, refine=False)
            self.max_changed = most
            budget = self.budget
            if not whole:
                return False
            if self.best[2] == people:
                break
        return True

    def _explore(self, budget: int, refine: bool) -> bool:
        """Whether it looked at everything."""
        self.budget = budget
        try:
            return self._look_at_all(refine)
        finally:
            self.spent += budget - max(0, self.budget)

    def _look_at_all(self, refine: bool) -> bool:
        seen: set[tuple[frozenset[tuple[str, str]], ...]] = set()
        try:
            self._visit(refine, seen)
        except OutOfBudget:
            # Its moves are not undone: it starts again from the plan.
            self.plan = {person: set(shifts) for person, shifts in self.base.items()}
            self.staff = {one: 0 for one in self.board.shifts} | staff(self.base)
            self.open = {
                one for one in self.targets if self.staff[one] < self.level[one]
            }
            self.left, self.added, self.removed = set(), set(), set()
            return False
        return True

    def _visit(
        self, refine: bool, seen: set[tuple[frozenset[tuple[str, str]], ...]]
    ) -> None:
        self.budget -= 4
        bound = self._bound()
        if bound > self.best[:3] or (bound == self.best[:3] and not refine):
            return
        if bound[2] > self.max_changed:
            return
        left = frozenset((one, "") for one in self.left)
        state = frozenset(self.added), frozenset(self.removed), left
        if state in seen:
            return
        seen.add(state)
        if all(self.staff[one] >= self.lowest[one] for one in self.open):
            cost = self._cost()
            if cost < self.best:
                self.best = cost
                self.best_plan = {
                    person: frozenset(shifts) for person, shifts in self.plan.items()
                }
        if not self.open:
            return
        name = min(self.open, key=self._urgency)
        shift = self.board.shifts[name]
        for move in self._moves(shift, refine):
            self._do(move)
            before = self.open
            opened = {one for _, one in move.lost if self.staff[one] < self.level[one]}
            self.open = (before | opened) - self.left
            if self.staff[name] >= self.level[name]:
                self.open = self.open - {name}
            if all(self.staff[one] >= self.lowest[one] for one in self.left):
                self._visit(refine, seen)
            self.open = before
            self._undo(move)
        if self.staff[name] >= self.lowest[name]:
            # Nobody more for this one.
            self.open = self.open - {name}
            self.left = self.left | {name}
            self._visit(refine, seen)
            self.left = self.left - {name}
            self.open = self.open | {name}

    def _urgency(self, name: str) -> tuple[bool, tuple[int, int, str, str]]:
        return self.staff[name] >= self.floor[name], order(self.board.shifts[name])


def smallest(
    board: Board,
    targets: Collection[str],
    since: int | None,
    excluded: Collection[str],
    budget: int,
) -> Repair:
    """The best plan found with a budget.

    When there is too much to look at, the search stays close to its first choices. So it also
    tries without each of the people that it disturbs, one after the other.
    """
    search = Search(board, targets, since, excluded, budget // 2)
    best = search.run()
    if best.proven:
        return best
    spent = search.spent
    share = budget // 2 // max(1, len(best.changed))
    for one in best.changed:
        if spent >= budget:
            break
        search = Search(board, targets, since, {*excluded, one}, share)
        other = search.run()
        spent += search.spent
        if other.cost < best.cost:
            best = replace(other, proven=False)
    return best


def checked(board: Board, repair: Repair) -> Repair:
    """Refuses a plan that breaks a rule which was respected. The search never gives one."""
    new = violations(board, repair.plan) - violations(board, board.plan)
    if new:
        raise RuntimeError(f"the solver broke {len(new)} rules")
    return repair


def repairs(
    board: Board,
    targets: Collection[str],
    since: int | None = None,
    excluded: Collection[str] = (),
    count: int = 3,
    budget: int = BUDGET,
) -> list[Repair]:
    """The smallest change that fills the targets, then others that need none of its people.

    So when somebody of the first one says no, the second one still holds. There is only one
    when it already disturbs many people: nobody compares such long lists.
    """
    found: list[Repair] = []
    without = set(excluded)
    for index in range(count):
        share = budget // (2 if index == 0 else 4)
        repair = smallest(board, targets, since, without, share)
        checked(board, repair)
        if not repair.changed:
            break
        found.append(repair)
        if len(repair.changed) > MAX_TO_CALL:
            break
        without.update(repair.changed)
    found.sort(key=lambda repair: repair.cost)
    # One that leaves more places free is not worth a look.
    return [one for one in found if one.cost[:2] == found[0].cost[:2]]


def fill(board: Board, since: int | None = None) -> Repair:
    """Fills every free place of the plan, one shift after the other, the hardest first."""
    start = board
    working = staff(board.plan)
    short = [
        shift
        for shift in board.shifts.values()
        if working.get(shift.id, 0) < shift.needed
        and (since is None or shift.start >= since)
    ]

    def able(shift: Shift) -> int:
        return sum(
            person.is_free(shift)
            and shift.post not in person.refuses
            and (not shift.skill or shift.skill in person.skills)
            for person in board.people.values()
        )

    ranks = {shift.id: able(shift) - shift.needed for shift in short}
    short.sort(key=lambda one: (ranks[one.id], order(one)))
    board = _seat_friends(board, short)
    missing = under = 0
    budget = FILL_TOTAL
    for shift in short:
        search = Search(board, [shift.id], since, budget=FILL_BUDGET)
        if not search.to_fill:
            continue
        found = search.seat()
        if found is None:
            search = Search(board, [shift.id], since, budget=FILL_BUDGET)
            repair = search.run() if budget > 0 else search.at_once()
            budget -= search.spent
            missing += repair.missing
            under += repair.under_minimum
            found = repair.plan
        # The absent keep what they were given: it shows what they left.
        board = replace(board, given=_with_absent(board, found))
    plan = board.plan
    changed = tuple(one for one in plan if plan[one] != start.plan[one])
    to_fill = sum(shift.needed - working.get(shift.id, 0) for shift in short)
    return checked(start, Repair(plan, under, missing, changed, 0, False, to_fill))


def _seat_friends(board: Board, short: list[Shift]) -> Board:
    """Gives their part to the friends first: later, a shift rarely has room for all of them."""
    seats = sum(shift.length * shift.needed for shift in board.shifts.values())
    part = seats // max(1, len(board.people))
    plan = dict(board.plan)
    working = staff(plan)
    for friends in board.circles.values():
        for shift in short:
            worked = sum(board.shifts[one].length for one in plan[friends[0].id])
            room = shift.needed - working.get(shift.id, 0)
            if worked + shift.length > part or len(friends) > room:
                continue
            # They come together, so they are not apart.
            if all(
                shift.id not in plan[one.id]
                and set(obstacles(board, plan, one, shift)) <= {"friends"}
                for one in friends
            ):
                plan |= {one.id: plan[one.id] | {shift.id} for one in friends}
                working[shift.id] = working.get(shift.id, 0) + len(friends)
    return replace(board, given=_with_absent(board, plan))


def _with_absent(board: Board, plan: Plan) -> dict[str, frozenset[str]]:
    return {
        person: plan[person]
        | (board.given.get(person, frozenset()) - board.plan[person])
        for person in board.people
    }
