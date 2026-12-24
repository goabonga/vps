# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""An invented village festival: 60 volunteers, 12 posts, three days, and three absences.

The first names are common ones and the numbers are of the range that France keeps for fiction
(06 39 98 xx xx): they reach nobody.
"""

import random
from datetime import datetime, timedelta
from functools import lru_cache

from vps_api.pied_leve.plan import Board, Person, Rules, Shift, minutes
from vps_api.pied_leve.sheet import Post, Row, Sheets, Volunteer, key
from vps_api.pied_leve.solver import fill

NAME = "Wash-house Nights"
CONTACT = "06 39 98 00 01"
ABSENT = ("Karim B.", "Louise M.", "Hugo P.")

NAMES = """
Adèle F., Amine T., Anaïs R., Antoine G., Aurore L., Bastien C., Bruno D., Camille V.,
Cécile H., Charlotte P., Clément J., Coralie N., Damien S., Delphine A., Diego M., Élise B.,
Émile R., Fanny C., Farid K., Florian L., Gabrielle T., Gaëlle D., Guillaume V., Hugo P.,
Ibrahim S., Inès G., Jade M., Jeanne L., Jérôme F., Jules A., Karim B., Laure C., Léo D.,
Lila H., Louise M., Lucas N., Manon E., Marc T., Margaux R., Mathis J., Maud P., Mehdi A.,
Mélanie S., Nadia B., Nicolas W., Noé G., Océane V., Olivier K., Paul C., Pauline D.,
Quentin M., Rachel T., Romane F., Samuel H., Sofia L., Théo B., Valentin R., Victor N.,
Yasmine C., Zoé J.
"""

POSTS = [
    Post("Welcome", "Meadow gate", ""),
    Post("Bar", "Wash-house hall", "adult"),
    Post("Drinks", "Under the lime trees", ""),
    Post("Pancakes", "Under the lime trees", ""),
    Post("Kitchen", "Village hall", ""),
    Post("Dishes", "Village hall", ""),
    Post("Parking", "Lower field", "adult"),
    Post("Shuttle", "Station and gate", "driver"),
    Post("Backstage", "Old school", ""),
    Post("Stage", "Main stage", "rigging"),
    Post("Recycling", "Whole site", ""),
    Post("Info", "Meadow gate", ""),
]

# For each day from the first one: the post, the hours, who is needed, and the least.
HOURS = """
0 Welcome 17-21 4 3 | 0 Bar 18-22 4 3 | 0 Bar 22-26 4 3 | 0 Drinks 18-23 3 2
0 Pancakes 18-23 3 2 | 0 Kitchen 16-20 3 2 | 0 Dishes 20-24 3 2 | 0 Parking 17-22 3 2
0 Shuttle 17-21 1 1 | 0 Shuttle 21-26 1 1 | 0 Backstage 16-22 2 1 | 0 Stage 15-19 3 3
0 Stage 19-25 3 2 | 0 Recycling 20-25 2 1 | 0 Info 17-22 1 1
1 Welcome 13-17 3 2 | 1 Welcome 17-22 3 3 | 1 Bar 14-18 3 2 | 1 Bar 18-22 4 3
1 Bar 22-26 4 3 | 1 Drinks 12-17 3 2 | 1 Drinks 17-22 2 2 | 1 Pancakes 12-17 2 1
1 Pancakes 17-22 3 2 | 1 Kitchen 9-14 3 2 | 1 Kitchen 15-20 3 2 | 1 Dishes 13-17 2 2
1 Dishes 20-24 3 2 | 1 Parking 13-18 3 2 | 1 Parking 18-23 3 2 | 1 Shuttle 12-17 1 1
1 Shuttle 17-22 1 1 | 1 Shuttle 22-26 1 1 | 1 Backstage 12-17 2 1 | 1 Backstage 17-23 2 1
1 Stage 10-15 3 2 | 1 Stage 15-20 3 2 | 1 Stage 20-26 3 2 | 1 Recycling 14-19 2 1
1 Recycling 19-25 2 1 | 1 Info 13-18 1 1 | 1 Info 18-23 1 1
2 Welcome 11-15 3 2 | 2 Welcome 15-18 2 1 | 2 Bar 12-15 3 2 | 2 Bar 15-19 3 2
2 Drinks 11-15 3 2 | 2 Pancakes 14-18 2 1 | 2 Kitchen 9-14 3 2 | 2 Dishes 13-17 3 2
2 Parking 11-15 2 1 | 2 Shuttle 11-15 1 1 | 2 Shuttle 15-19 1 1 | 2 Backstage 11-17 1 1
2 Stage 10-14 2 2 | 2 Stage 18-22 4 3 | 2 Recycling 14-19 3 2 | 2 Info 11-17 1 1
"""

FRIENDS = [("Camille V.", "Océane V."), ("Léo D.", "Lila H."), ("Jade M.", "Manon E.")]
RULES = Rules(pause=30, rest=9 * 60, day_limit=9 * 60)


def _people() -> list[Volunteer]:
    pick = random.Random(12)  # noqa: S311
    names = [" ".join(one.split()) for one in NAMES.replace("\n", " ").split(",")]
    posts = [post.name for post in POSTS]
    people = []
    for index, name in enumerate(names):
        skills = [
            skill
            for skill, share in (("adult", 0.8), ("driver", 0.35), ("rigging", 0.3))
            if pick.random() < share
        ]
        # Driving a van without being an adult would be odd.
        if "driver" in skills and "adult" not in skills:
            skills.insert(0, "adult")
        wishes = pick.sample(posts, pick.choice([0, 1, 2, 2]))
        others = [post for post in posts if post not in wishes]
        people.append(
            Volunteer(
                name=name,
                contact=f"06 39 98 {10 + index} {pick.randint(10, 99)}",
                skills=skills,
                wishes=wishes,
                refuses=pick.sample(others, pick.choice([0, 0, 0, 1, 1, 2])),
                standby=pick.random() < 0.2,
            )
        )
    for friends in FRIENDS:
        for person in people:
            if person.name in friends:
                person.circle = key(friends[0])
                person.skills = ["adult"]
    return people


def next_friday(today: datetime) -> datetime:
    """The first one that is a week away at least."""
    midnight = today.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight + timedelta(days=7 + (4 - midnight.weekday()) % 7)


@lru_cache(maxsize=2)
def example(friday: datetime) -> Sheets:
    """The festival that starts on this day, with a plan that the solver filled."""
    people = _people()
    pick = random.Random(3)  # noqa: S311
    for person in people:
        if not person.circle and pick.random() < 0.2:
            day = friday + timedelta(days=pick.choice([0, 2]))
            person.away = [(day, day + timedelta(days=1))]
    shifts = []
    for line in HOURS.replace("\n", "|").split("|"):
        if not line.strip():
            continue
        number, post, hours, needed, minimum = line.split()
        start, end = (timedelta(hours=int(one)) for one in hours.split("-"))
        first = friday + timedelta(days=int(number))
        shifts.append(
            Row(post, first + start, first + end, int(needed), int(minimum), [])
        )
    skills = {post.name: post.skill for post in POSTS}
    board = Board(
        {
            str(index): Shift(
                id=str(index),
                post=row.post,
                start=minutes(row.starts_at),
                end=minutes(row.ends_at),
                needed=row.needed,
                minimum=row.minimum,
                skill=skills[row.post],
            )
            for index, row in enumerate(shifts)
        },
        {
            one.name: Person(
                id=one.name,
                name=one.name,
                skills=frozenset(one.skills),
                circle=one.circle,
                wishes=frozenset(one.wishes),
                refuses=frozenset(one.refuses),
                standby=one.standby,
                away=tuple((minutes(start), minutes(end)) for start, end in one.away),
            )
            for one in people
        },
        {},
        RULES,
    )
    for name, given in fill(board).plan.items():
        for index in given:
            shifts[int(index)].team.append(name)
    return Sheets(people, POSTS, shifts)
