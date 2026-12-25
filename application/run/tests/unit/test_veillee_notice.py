# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""Unit tests of the reading of a record, in each shape of the BOAMP. The buyers are invented,
the shapes are the ones of real records."""

import json
from datetime import UTC, datetime
from typing import Any

import pytest

from vps_run.veillee.notice import correction_of, place, read


def record(donnees: Any, **values: Any) -> dict[str, Any]:
    return {
        "idweb": "27-101",
        "objet": "Rénovation de l&amp;#39;école",
        "nature": "APPEL_OFFRE",
        "etat": "INITIAL",
        "code_departement": ["49"],
        "dateparution": "2027-01-04",
        "datelimitereponse": "2027-01-29T12:00:00+00:00",
        "nomacheteur": "Commune de Val-Lorème",
        "annonce_lie": None,
        "donnees": json.dumps(donnees),
        **values,
    }


NATIONAL: dict[str, Any] = {
    "FNSimple": {
        "organisme": {"ville": "Val-Lorème", "cp": "49130"},
        "initial": {
            "communication": {
                "urlDocConsul": "https://achats.example/dce?id=1",
                "nomContact": "Mme Durand",
            },
            "procedure": {
                "procedureAdapteeO": "",
                "capaciteTech": "Lot 2 : Qualibat 5112",
                "techAchat": {"accordCadre": ""},
                "dateReceptionOffres": "2027-01-29T12:00:00",
                "nbCandidatReduit": {"non": ""},
                "criteresAttrib": "Prix : 60 %",
            },
            "natureMarche": {
                "intitule": "Rénovation",
                "codeCPV": {"objetPrincipal": {"classPrincipale": "45000000"}},
                "description": "Travaux. Contacter Mme Anne Durand au 02 41 00 00 00.",
                "lieuExecution": "FRG02 - Maine-et-Loire, 1 rue des Lilas 49 130 Val-Lorème",
                "dureeMois": "8",
                "valeurEstimee": {
                    "@devise": "EUR",
                    "fourchette": {"valeurBasse": "1", "valeurHaute": "300000"},
                },
                "reservationMarche": {"non": ""},
                "lotsMarche": {"oui": {"#text": "true"}},
            },
            "lots": {
                "lot": [
                    {
                        "description": "Lot n°01 : Gros œuvre",
                        "estimationValeur": {"valeur": "0.00"},
                    },
                    {
                        "description": "02 - Plomberie. Remplacement des réseaux",
                        "codeCPV": {"objetPrincipal": {"classPrincipale": "45330000"}},
                        "estimationValeur": {"@devise": "EUR", "valeur": "48000"},
                        "lieuExecutionLivraison": "49130 Val-Lorème",
                    },
                ]
            },
            "informComplementaire": {"oui": {"visiteDetail": "Obligatoire"}},
        },
    }
}


def test_a_national_notice_is_read() -> None:
    notice = read(record(NATIONAL))

    assert notice
    content = notice.content
    assert notice.title == "Rénovation de l'école"
    assert content["place"]["postcode"] == "49130"
    assert content["place"]["text"].startswith("Maine-et-Loire")
    assert (content["amount"], content["months"]) == (300_000, 8)
    assert content["split"] and content["framework"]
    assert not content["restricted"] and not content["reserved"]
    first, second = content["lots"]
    assert (first["number"], first["title"]) == ("1", "Gros œuvre")
    # Nothing costs 0 euro: the buyer does not say.
    assert first["amount"] is None
    assert (second["number"], second["title"]) == ("2", "Plomberie")
    assert (second["amount"], second["cpv"]) == (48_000, ["45330000"])
    assert content["visit"] == "Visite : Obligatoire"
    assert content["documents"] == "https://achats.example/dce?id=1"


def test_the_hour_of_a_national_notice_is_the_one_of_paris() -> None:
    """The API says that this same hour is in UTC: a bid would arrive an hour late."""
    notice = read(record(NATIONAL))

    assert notice
    assert notice.deadline == datetime(2027, 1, 29, 11, tzinfo=UTC)


def test_nobody_is_named() -> None:
    notice = read(record(NATIONAL))

    assert notice
    kept = json.dumps(notice.content, ensure_ascii=False)
    assert "Durand" not in kept
    assert "02 41" not in kept


def test_a_lot_alone_is_not_in_a_list() -> None:
    changed = json.loads(json.dumps(NATIONAL))
    changed["FNSimple"]["initial"]["lots"] = {"lot": {"description": "Lot 4 Peinture"}}

    notice = read(record(changed))

    assert notice
    assert [lot["title"] for lot in notice.content["lots"]] == ["Peinture"]


def european(*lots: dict[str, Any]) -> dict[str, Any]:
    organisations = [
        {
            "efac:Company": {
                "cac:PartyIdentification": {"cbc:ID": {"#text": "ORG-0002"}},
                "cac:PostalAddress": {
                    "cbc:CityName": "Angers",
                    "cbc:PostalZone": "49100",
                },
            }
        }
    ]
    extension = {
        "ext:UBLExtension": {
            "ext:ExtensionContent": {
                "efext:EformsExtension": {
                    "efac:Organizations": {"efac:Organization": organisations}
                }
            }
        }
    }
    return {
        "EFORMS": {
            "ContractNotice": {
                "ext:UBLExtensions": extension,
                "cac:ContractingParty": {
                    "cac:Party": {
                        "cac:PartyIdentification": {"cbc:ID": {"#text": "ORG-0002"}}
                    }
                },
                "cac:TenderingProcess": {"cbc:ProcedureCode": {"#text": "restricted"}},
                "cac:ProcurementProject": {"cbc:Description": {"#text": "Un collège"}},
                "cac:ProcurementProjectLot": list(lots),
            }
        }
    }


def european_lot(number: str, name: str) -> dict[str, Any]:
    return {
        "cbc:ID": {"#text": f"LOT-000{number}"},
        "cac:TenderingTerms": {
            "cac:TendererQualificationRequest": [
                {
                    "cac:SpecificTendererRequirement": {
                        "cbc:TendererRequirementTypeCode": {
                            "@listName": "reserved-procurement",
                            "#text": "none",
                        }
                    }
                }
            ]
        },
        "cac:TenderingProcess": {
            "cac:TenderSubmissionDeadlinePeriod": {
                "cbc:EndDate": "2027-01-28+01:00",
                "cbc:EndTime": "12:00:00+01:00",
            },
            "cac:ContractingSystem": [
                {"cbc:ContractingSystemTypeCode": {"#text": "none"}}
            ],
        },
        "cac:ProcurementProject": {
            "cbc:ID": {"#text": number},
            "cbc:Name": {"#text": name},
            "cbc:Description": {"#text": name},
            "cac:RequestedTenderTotal": {
                "cbc:EstimatedOverallContractAmount": {
                    "@currencyID": "EUR",
                    "#text": "1200000",
                }
            },
            "cac:MainCommodityClassification": {
                "cbc:ItemClassificationCode": {"#text": "45331000"}
            },
            "cac:RealizedLocation": {
                "cac:Address": {"cbc:PostalZone": "49300", "cbc:CityName": "Chênebourg"}
            },
            "cac:PlannedPeriod": {
                "cbc:DurationMeasure": {"@unitCode": "YEAR", "#text": "2"}
            },
        },
    }


def test_a_european_notice_is_read() -> None:
    lots = european_lot("3", "Lot 3 : Plomberie"), european_lot("4", "Peinture")
    notice = read(record(european(*lots)))

    assert notice
    content = notice.content
    assert notice.deadline == datetime(2027, 1, 28, 11, tzinfo=UTC)
    assert content["restricted"] and not content["reserved"]
    assert not content["framework"]
    assert content["buyer"]["postcode"] == "49100"
    first, second = content["lots"]
    assert (first["number"], first["title"]) == ("3", "Plomberie")
    assert (first["amount"], first["months"]) == (1_200_000, 24)
    assert first["place"]["postcode"] == "49300"
    assert (second["number"], second["title"]) == ("4", "Peinture")


def test_a_european_notice_with_one_lot_is_a_whole_contract() -> None:
    notice = read(record(european(european_lot("0", "Plomberie"))))

    assert notice
    assert notice.content["lots"] == []
    assert notice.content["amount"] == 1_200_000
    assert notice.content["cpv"] == ["45331000"]


def test_an_older_notice_is_read() -> None:
    old = {
        "MAPA": {
            "organisme": {"adr": {"cp": "49000", "ville": "Angers"}},
            "initial": {
                "description": {
                    "objet": "Toiture",
                    "lieuExecutionLivraison": {"cp": "49130", "ville": "Val-Lorème"},
                },
                "delais": {"receptionOffres": "2027-01-15T12:00:00.000+01:00"},
                "lots": {
                    "lot": [{"numLot": "1", "description": "Couverture\nEn ardoise"}]
                },
                "criteres": {
                    "criterePondere": [{"critere": "Prix", "criterePCT": "50"}]
                },
            },
        }
    }
    notice = read(record(old))

    assert notice
    assert notice.deadline == datetime(2027, 1, 15, 11, tzinfo=UTC)
    assert notice.content["lots"][0]["title"] == "Couverture"
    assert notice.content["criteria"] == "Prix : 50 %"
    assert notice.content["place"]["postcode"] == "49130"


@pytest.mark.parametrize(
    "donnees",
    [
        None,
        [],
        "text",
        {},
        {"FNSimple": None},
        {"FNSimple": {"initial": []}},
        {"FNSimple": {"initial": {"natureMarche": 3, "lots": {"lot": [None, 4, []]}}}},
        {"EFORMS": {"ContractNotice": {"cac:ProcurementProjectLot": [1, None]}}},
        {"MAPA": {"initial": {"lots": "", "criteres": {"criterePondere": [[]]}}}},
    ],
)
def test_a_shape_that_is_not_known_keeps_the_notice(donnees: Any) -> None:
    notice = read(record(donnees))

    assert notice
    assert notice.title == "Rénovation de l'école"


@pytest.mark.parametrize(
    "values",
    [
        {"idweb": None},
        {"idweb": "27-1; DROP TABLE"},
        {"dateparution": "soon"},
    ],
)
def test_a_record_without_an_identity_is_left(values: dict[str, Any]) -> None:
    assert read(record({}, **values)) is None


def test_only_an_address_of_the_web_is_a_link() -> None:
    changed = json.loads(json.dumps(NATIONAL))
    talk = changed["FNSimple"]["initial"]["communication"]
    talk["urlDocConsul"] = "javascript:alert(1)"

    notice = read(record(changed))

    assert notice
    assert notice.content["documents"] == ""


@pytest.mark.parametrize(
    ("text", "postcode"),
    [
        ("35 000 Rennes", "35000"),
        ("Rennes (35000)", "35000"),
        ("budget de 35 000 €", None),
        ("SIRET 21490130400017", None),
        ("Gironde", None),
    ],
)
def test_the_postal_code_of_a_place(text: str, postcode: str | None) -> None:
    assert place(text)["postcode"] == postcode


@pytest.mark.parametrize(
    ("text", "latest"),
    [
        ("Au lieu de 11/01/2027 à 19h00, lire 18/01/2027 à 19h00", "2027-01-18"),
        ("fixée au mardi 12 janvier 2027 à 11h30", "2027-01-12"),
        ("le lot 3 est supprimé, 45/13/2027", None),
    ],
)
def test_a_correction_gives_its_last_date(text: str, latest: str | None) -> None:
    donnees = {"FNSimple": {"rectificatif": {"infosRectif": text}}}

    found = correction_of(record(donnees, idweb="27-200"))

    assert found
    assert found["text"] == text
    assert found.get("latest") == latest
