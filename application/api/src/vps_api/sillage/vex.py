# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The answers of the vendor about a version, as a CycloneDX VEX document.

https://cyclonedx.org/capabilities/vex/. What the vendor has not looked at has no analysis:
the document does not say more than the vendor did.
"""

from datetime import datetime
from typing import Any
from uuid import uuid4

from vps_api.sillage.findings import Affected, Finding, Known
from vps_api.sillage.purl import Purl
from vps_api.sillage.store import VersionView

_STATES = {
    "investigating": "in_triage",
    "affected": "exploitable",
    "not_affected": "not_affected",
    # This version keeps the vulnerability: the answer is to update.
    "fixed": "exploitable",
}
_METHODS = {
    "CVSS:3.0": "CVSSv3",
    "CVSS:3.1": "CVSSv31",
    "CVSS:4.0": "CVSSv4",
}


def _date(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds").replace("+00:00", "Z")


def purl_of(component: Affected) -> str:
    """The package URL of a component, from the name that its developers use."""
    separator = ":" if component.ecosystem == "maven" else "/"
    namespace, _, name = component.package.rpartition(separator)
    return str(Purl(component.ecosystem, namespace, name, component.version))


def _rating(advisory: Known) -> dict[str, Any]:
    rating: dict[str, Any] = {
        "source": {"name": advisory.source},
        "severity": advisory.severity,
    }
    if advisory.score is not None:
        rating["score"] = advisory.score
    if advisory.vector:
        rating["vector"] = advisory.vector
        rating["method"] = _METHODS.get(advisory.vector.partition("/")[0], "other")
    return rating


def _analysis(finding: Finding) -> dict[str, Any]:
    last = finding.history[0]
    analysis: dict[str, Any] = {
        "state": _STATES[last.status],
        "firstIssued": _date(finding.history[-1].created_at),
        "lastUpdated": _date(last.created_at),
    }
    if last.justification:
        analysis["justification"] = last.justification
    details = [f"Fixed in {last.fixed_in}."] if last.fixed_in else []
    if last.fixed_in:
        analysis["response"] = ["update"]
    if details or last.detail:
        analysis["detail"] = " ".join([*details, last.detail]).strip()
    return analysis


def _vulnerability(finding: Finding) -> dict[str, Any]:
    vulnerability = finding.vulnerability
    source = vulnerability.told
    entry: dict[str, Any] = {
        "bom-ref": vulnerability.key,
        "id": vulnerability.key,
        "source": {
            "name": f"{source.source} (OSV.dev)" if source.licence else "OSV.dev",
            "url": f"https://osv.dev/vulnerability/{source.id}",
        },
        "ratings": [_rating(vulnerability.rated)],
        "affects": [{"ref": purl_of(item)} for item in finding.components],
    }
    references = [
        {
            "id": advisory.id,
            "source": {
                "name": advisory.source,
                "url": f"https://osv.dev/vulnerability/{advisory.id}",
            },
        }
        for advisory in vulnerability.advisories
        if advisory.id != vulnerability.key
    ]
    if references:
        entry["references"] = references
    if source.summary:
        entry["description"] = source.summary
    if vulnerability.published:
        entry["published"] = _date(vulnerability.published)
    if finding.history:
        entry["analysis"] = _analysis(finding)
    return entry


def vex_of(view: VersionView, now: datetime) -> dict[str, Any]:
    """The VEX document of a version."""
    components = {
        purl_of(item): item for finding in view.findings for item in finding.components
    }
    return {
        "$schema": "http://cyclonedx.org/schema/bom-1.6.schema.json",
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "serialNumber": f"urn:uuid:{uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": _date(now),
            "component": {
                "type": "application",
                "bom-ref": "product",
                "name": view.product.name,
                "version": view.version.name,
            },
        },
        "components": [
            {
                "type": "library",
                "bom-ref": purl,
                "name": item.package,
                "version": item.version,
                "purl": purl,
            }
            for purl, item in sorted(components.items())
        ],
        "vulnerabilities": [_vulnerability(finding) for finding in view.findings],
    }
