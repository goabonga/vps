# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""What sillage reads and writes in the database."""

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from uuid import UUID

from sqlalchemy import delete, false, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from vps_api.sillage.findings import (
    Affected,
    Choice,
    Finding,
    Found,
    Known,
    Vulnerability,
    find,
    merge,
)
from vps_api.sillage.limits import problem
from vps_api.sillage.sbom import Sbom
from vps_bdd.models.sillage import (
    Advisory,
    Component,
    Decision,
    Match,
    Product,
    Run,
    Space,
    Token,
    Version,
    VersionComponent,
)

MAX_SPACES = 5_000
MAX_PRODUCTS = 20
MAX_VERSIONS = 200
MAX_TOKENS = 10
MAX_SPACE_COMPONENTS = 100_000
# About 300 MB of rows: the disk is shared with everything else.
MAX_COMPONENTS = 3_000_000
MAX_DECISIONS = 20_000
UNUSED = timedelta(days=365)


def utc_now() -> datetime:
    return datetime.now(UTC)


def space_of(session: Session, secret_hash: bytes) -> Space | None:
    """The space of a secret link. Using it puts off its end."""
    space = session.scalar(select(Space).where(Space.secret_hash == secret_hash))
    if space:
        _touch(session, space)
    return space


def _touch(session: Session, space: Space) -> None:
    now = utc_now()
    if space.used_at < now - timedelta(days=1):
        # The day is enough, and tells less about who works when.
        space.used_at = now.replace(hour=0, minute=0, second=0, microsecond=0)
        session.commit()


def product_of_token(session: Session, secret_hash: bytes) -> Product | None:
    row = session.execute(
        select(Token, Product, Space)
        .join(Product, Product.id == Token.product_id)
        .join(Space, Space.id == Product.space_id)
        .where(Token.secret_hash == secret_hash)
    ).one_or_none()
    if row is None:
        return None
    row.Token.used_at = utc_now()
    _touch(session, row.Space)
    session.commit()
    return row.Product  # type: ignore[no-any-return]


def lock(session: Session, space: UUID) -> None:
    """One write at a time in a space, so that its limits hold."""
    found = session.scalar(select(Space.id).where(Space.id == space).with_for_update())
    if found is None:
        raise problem(404, "not_found", "this space does not exist any more")


def product_in(session: Session, space: UUID, product: UUID) -> Product:
    found = session.scalar(
        select(Product).where(Product.id == product, Product.space_id == space)
    )
    if found is None:
        raise problem(404, "not_found", "this product does not exist")
    return found


def version_in(session: Session, space: UUID, version: UUID) -> Version:
    found = session.scalar(
        select(Version)
        .join(Product, Product.id == Version.product_id)
        .where(Version.id == version, Product.space_id == space)
    )
    if found is None:
        raise problem(404, "not_found", "this version does not exist")
    return found


@dataclass(frozen=True)
class Shipment:
    """What the vendor tells about a version, beside its components."""

    shipped_on: date | None = None
    supported_until: date | None = None
    customers: int | None = None


def save_version(
    session: Session,
    product: Product,
    name: str,
    content: bytes,
    sbom: Sbom,
    shipment: Shipment,
) -> Version:
    """Keeps the components of a version, in place of the ones that it had."""
    lock(session, product.space_id)
    version = session.scalar(
        select(Version).where(Version.product_id == product.id, Version.name == name)
    )
    count, versions = session.execute(
        select(
            func.coalesce(func.sum(Version.component_count), 0), func.count(Version.id)
        )
        .join(Product, Product.id == Version.product_id)
        .where(Product.space_id == product.space_id)
    ).one()
    added = len(sbom.components) - (version.component_count if version else 0)
    if version is None and versions >= MAX_VERSIONS:
        raise problem(409, "full", f"a space holds {MAX_VERSIONS} versions")
    if added > 0 and count + added > MAX_SPACE_COMPONENTS:
        raise problem(409, "full", f"a space holds {MAX_SPACE_COMPONENTS} components")
    total = session.scalar(select(func.sum(Version.component_count))) or 0
    if added > 0 and total + added > MAX_COMPONENTS:
        raise problem(503, "service_full", "the service is full")

    digest = sha256(content).hexdigest()
    if version is None:
        version = Version(product_id=product.id, name=name, shipped_on=utc_now().date())
        session.add(version)
    elif version.digest != digest:
        # Other components: what is found in them is not news.
        version.first_checked_at = None
    version.shipped_on = shipment.shipped_on or version.shipped_on
    version.supported_until = shipment.supported_until or version.supported_until
    if shipment.customers is not None:
        version.customers = shipment.customers
    version.format = sbom.format
    version.digest = digest
    version.component_count = len(sbom.components)
    version.skipped = [
        [item.name, item.version, str(item.reason)] for item in sbom.skipped
    ]
    version.uploaded_at = version.check_requested_at = utc_now()
    session.flush()

    session.execute(
        delete(VersionComponent).where(VersionComponent.version_id == version.id)
    )
    if sbom.components:
        # Sorted by package URL: two uploads take their locks in the same order.
        statement = insert(Component)
        numbers = session.scalars(
            statement.on_conflict_do_update(
                index_elements=[Component.purl],
                set_={"purl": statement.excluded.purl},
            ).returning(Component.id),
            [
                {
                    "purl": item.purl,
                    "ecosystem": item.ecosystem,
                    "package": item.package,
                    "version": item.version,
                }
                for item in sbom.components
            ],
        ).all()
        session.execute(
            insert(VersionComponent),
            [{"version_id": version.id, "component_id": number} for number in numbers],
        )
    return version


@dataclass
class VersionView:
    """A version, with what is known of it."""

    product: Product
    version: Version
    findings: list[Finding]
    # The components that OSV does not understand.
    refused: list[Affected]
    # When its oldest answer was given, nothing before the first one.
    checked_at: datetime | None


@dataclass
class View:
    """A part of a space."""

    products: list[Product]
    versions: list[VersionView] = field(default_factory=list)


def _known(row: Advisory) -> Known:
    return Known(
        row.id,
        row.aliases,
        row.source,
        row.licence,
        row.summary,
        row.severity,
        row.severity_origin,
        row.score,
        row.vector,
        row.published,
        row.fixed,
        row.previous_severity,
        row.severity_changed_at,
    )


def _choice(row: Decision) -> Choice:
    return Choice(
        row.id,
        row.vulnerability,
        row.status,
        row.justification,
        row.detail,
        row.fixed_in,
        row.author,
        row.created_at,
    )


def load(
    session: Session,
    space: UUID,
    product: UUID | None = None,
    version: UUID | None = None,
    gone_since: datetime | None = None,
) -> View:
    """The versions of a space, of one product, or a single one, with their findings.

    With gone_since, what OSV withdrew since then is there too.
    """
    wanted = select(Product).where(Product.space_id == space)
    if product:
        wanted = wanted.where(Product.id == product)
    products = {row.id: row for row in session.scalars(wanted.order_by(Product.name))}
    query = select(Version).where(Version.product_id.in_(products))
    if version:
        query = query.where(Version.id == version)
    versions = session.scalars(
        query.order_by(Version.shipped_on.desc(), Version.name.desc())
    ).all()
    identifiers = [row.id for row in versions]

    shown = or_(
        Match.gone_at.is_(None),
        Match.gone_at >= gone_since if gone_since else false(),
    )
    matches = session.execute(
        select(
            VersionComponent.version_id,
            Match.component_id,
            Match.advisory_id,
            Match.found_at,
            Match.gone_at,
        )
        .join(Match, Match.component_id == VersionComponent.component_id)
        .where(VersionComponent.version_id.in_(identifiers), shown)
    ).all()
    refused = session.execute(
        select(VersionComponent.version_id, Component.id)
        .join(Component, Component.id == VersionComponent.component_id)
        .where(VersionComponent.version_id.in_(identifiers), Component.refused)
    ).all()
    checks: dict[UUID, datetime | None] = {
        identifier: None if missing else oldest
        for identifier, oldest, missing in session.execute(
            select(
                VersionComponent.version_id,
                func.min(Component.checked_at),
                func.bool_or(Component.checked_at.is_(None)),
            )
            .join(Component, Component.id == VersionComponent.component_id)
            .where(VersionComponent.version_id.in_(identifiers))
            .group_by(VersionComponent.version_id)
        )
    }
    numbers = {row.component_id for row in matches} | {row.id for row in refused}
    components = {
        row.id: Affected(row.id, row.ecosystem, row.package, row.version)
        for row in session.scalars(select(Component).where(Component.id.in_(numbers)))
    }
    advisories = session.scalars(
        select(Advisory).where(Advisory.id.in_({row.advisory_id for row in matches}))
    )
    vulnerabilities = merge([_known(row) for row in advisories])
    choices: dict[UUID, list[Choice]] = {}
    for decision in session.scalars(
        select(Decision).where(Decision.version_id.in_(identifiers))
    ):
        choices.setdefault(decision.version_id, []).append(_choice(decision))

    found: dict[UUID, list[Found]] = {}
    for row in matches:
        found.setdefault(row.version_id, []).append(
            Found(
                components[row.component_id], row.advisory_id, row.found_at, row.gone_at
            )
        )
    not_understood: dict[UUID, list[Affected]] = {}
    for version_id, number in refused:
        not_understood.setdefault(version_id, []).append(components[number])
    return View(
        list(products.values()),
        [
            VersionView(
                products[row.product_id],
                row,
                find(found.get(row.id, ()), vulnerabilities, choices.get(row.id, ())),
                not_understood.get(row.id, []),
                # Without any component to check, the upload is the only answer.
                checks.get(row.id) if row.component_count else row.uploaded_at,
            )
            for row in versions
        ],
    )


def last_runs(session: Session) -> tuple[datetime | None, Run | None]:
    """When OSV answered for the last time, and its outage when there is one now."""
    answered = session.scalar(select(func.max(Run.finished_at)).where(Run.error == ""))
    last = session.scalar(select(Run).order_by(Run.finished_at.desc()).limit(1))
    return answered, last if last and last.error else None


def request_check(session: Session, product: UUID) -> None:
    session.execute(
        update(Version)
        .where(Version.product_id == product, Version.check_requested_at.is_(None))
        .values(check_requested_at=utc_now())
    )


def named(findings: Sequence[Finding], name: str) -> Vulnerability | None:
    """The vulnerability that has this name, whichever of its names it is."""
    for finding in findings:
        if name in finding.vulnerability.identifiers:
            return finding.vulnerability
    return None


def add_decisions(
    session: Session, views: Iterable[tuple[UUID, str]], decision: dict[str, str]
) -> None:
    """Writes the same decision for each version, with the name that it knows."""
    session.add_all(
        Decision(version_id=version, vulnerability=name, **decision)
        for version, name in views
    )


def count_decisions(session: Session, space: UUID) -> int:
    return (
        session.scalar(
            select(func.count(Decision.id))
            .join(Version, Version.id == Decision.version_id)
            .join(Product, Product.id == Version.product_id)
            .where(Product.space_id == space)
        )
        or 0
    )


def by_severity(findings: Iterable[Finding]) -> dict[str, int]:
    return dict(Counter(finding.vulnerability.severity for finding in findings))
