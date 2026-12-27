# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris
"""An invented town, to see a sheet without asking anybody.

Its results have the form of the public ones and go through the same code. They show what is
hard to read: two networks in a town, a plant that only gives a part of the water, results
below what a laboratory can measure, a substance that nobody looked for. Its names and its
conclusions are in French, as the ones of the public service.
"""

from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

from vps_api.carafe.hubeau import HISTORY, PERIOD, Link
from vps_api.carafe.sheet import Results, Sheet, make_sheet

TOWN = "example"
NAME = "Fontvive-sur-Aure"
VALLEY, HEIGHTS = "EXAMPLE01", "EXAMPLE02"
LINKS = [
    Link(VALLEY, "FONTVIVE BOURG", "Le Bourg, Les Prés", "2010-09-07"),
    Link(HEIGHTS, "FONTVIVE HAUT", "Le Cros", "2010-09-07"),
]
# The public results are about two months late.
LATE = timedelta(days=55)

FINE = (
    "Eau d'alimentation conforme aux exigences de qualité en vigueur pour l'ensemble des"
    " paramètres mesurés."
)
GERMS = (
    "Eau d'alimentation non conforme aux limites de qualité : présence d'Escherichia coli."
    " L'exploitant a été informé et un nouveau prélèvement a été demandé."
)
PESTICIDE = (
    "Eau non conforme à la limite de qualité pour le paramètre chloridazone desphényl. La"
    " teneur mesurée ne dépasse pas la valeur sanitaire : elle n'entraîne pas de restriction"
    " d'usage."
)
SOFT = (
    "Eau d'alimentation conforme aux limites de qualité mais ne satisfaisant pas à la"
    " référence de qualité pour l'équilibre calcocarbonique. Cette eau est agressive."
)

COUNTED = "n/(100mL)"
Row = dict[str, Any]
# Code, name, text, unit, limit, reference.
Line = tuple[str, str, str, str, str, str]


def germs(coli: str = "0") -> list[Line]:
    none = f"<=0 {COUNTED}"
    return [
        ("ECOLI", "Escherichia coli /100ml - MF", coli, COUNTED, none, ""),
        ("STRF", "Entérocoques /100ml-MS", "<1", COUNTED, none, ""),
        ("CTF", "Bactéries coliformes /100ml-MS", coli, COUNTED, "", none),
        ("CL2LIB", "Chlore libre", "0,18", "mg(Cl2)/L", "", ""),
        ("CLO2", "Bioxyde de chlore mg/L ClO2", "N.M.", "mg/L", "", ""),
        ("TURBNFU", "Turbidité néphélométrique NFU", "<0,30", "NFU", "", "<=2 NFU"),
    ]


def nitrates(text: str) -> Line:
    return ("NO3", "Nitrates (en NO3)", text, "mg/L", "<=50 mg/L", "")


def pesticides(residue: str, total: str) -> list[Line]:
    one, unit = "<=0,1 µg/L", "µg/L"
    names = ["Atrazine", "Bentazone", "Glyphosate", "Métazachlore", "S-Métolachlore"]
    return [
        ("CLDZ_D", "Chloridazone desphényl", residue, unit, one, ""),
        ("CLDZ_MD", "Chloridazone méthyl desphényl", "0,031", unit, one, ""),
        ("ADET", "Atrazine déséthyl", "0,012", unit, one, ""),
        ("HYDMAL", "Hydrazide maléïque", "<0,50", unit, one, ""),
        *((name.upper(), name, "<0,010", unit, one, "") for name in names),
        ("PESTOT", "Total des pesticides analysés", total, unit, "<=0,5 µg/L", ""),
    ]


def others() -> list[Line]:
    pfas = "Somme de 20 substances perfluoroalkylées (PFAS)"
    return [
        ("SPFAS", pfas, "0,021", "µg/L", "<=0,1 µg/L", ""),
        ("AS", "Arsenic", "<2", "µg/L", "<=10 µg/L", ""),
        ("CLVYL", "Chlorure de vinyl monomère", "<0,15", "µg/L", "<=0.5 µg/L", ""),
        ("BRATE", "Bromates", "<3", "µg/L", "<=10 µg/L", ""),
        ("THM4", "Trihalométhanes (4 substances)", "14", "µg/L", "<=100 µg/L", ""),
    ]


def sample(
    network: str,
    id: str,
    day: date,
    lines: list[Line],
    *,
    conclusion: str = FINE,
    flags: str = "CCCC",
    plant: tuple[str, str, str] = ("", "", ""),
) -> Iterator[Row]:
    name = next(link.name for link in LINKS if link.code == network)
    code, plant_name, share = plant
    for line in lines:
        yield {
            "code_prelevement": id,
            "date_prelevement": f"{day}T09:30:00Z",
            "code_parametre_se": line[0],
            "libelle_parametre": line[1],
            "resultat_alphanumerique": line[2],
            # Only words are ranked by it: 4 is an aggressive water.
            "resultat_numerique": 4.0 if line[0] == "CALCOC2" else 0.0,
            "libelle_unite": line[3],
            "limite_qualite_parametre": line[4],
            "reference_qualite_parametre": line[5],
            "nom_commune": NAME.upper(),
            "nom_distributeur": "AURE WATER (INVENTED)",
            "conclusion_conformite_prelevement": conclusion,
            "conformite_limites_bact_prelevement": flags[0],
            "conformite_limites_pc_prelevement": flags[1],
            "conformite_references_bact_prelevement": flags[2],
            "conformite_references_pc_prelevement": flags[3],
            "code_installation_amont": code,
            "nom_installation_amont": plant_name,
            "reseaux": [{"code": network, "nom": name, "debit": share}],
        }


def valley(last: date) -> Iterator[Row]:
    """The town centre: a residue of pesticide over its limit in one of the two sources."""
    station = ("EXAMPLE91", "STATION DES PRÉS", "70 %")
    well = ("EXAMPLE92", "FORAGE DU CHÊNE", "30 %")

    def ago(days: int) -> date:
        return last - timedelta(days=days)

    for month in range(12):
        day = ago(30 * month)
        lines = [*germs(), nitrates(f"{31 + month % 4},{month % 7}")]
        if month == 3:
            lines = [*germs("3"), nitrates("33,0")]
            yield from sample(
                VALLEY, "D103", day, lines, conclusion=GERMS, flags="NCNC"
            )
            yield from sample(VALLEY, "D103B", day + timedelta(days=4), germs())
            continue
        yield from sample(VALLEY, f"D{100 + month}", day, lines)
    for turn, days in enumerate((21, 200)):
        lines = [*pesticides("0,042", "0,085"), *others(), nitrates("29,4")]
        yield from sample(VALLEY, f"D20{turn}", ago(days), lines, plant=station)
    # From the most recent. The older ones only tell since when.
    residues = [
        "0,148",
        "0,161",
        "0,132",
        "0,117",
        "0,094",
        "0,088",
        "0,102",
        "0,079",
        "0,071",
        "<0,050",
    ]
    for turn, residue in enumerate(residues):
        over = residue in ("0,148", "0,161", "0,132", "0,117", "0,102")
        yield from sample(
            VALLEY,
            f"D30{turn}",
            ago(12 + turn * 88),
            [*pesticides(residue, "0,191"), nitrates("43,8")],
            conclusion=PESTICIDE if over else FINE,
            flags="CNCC" if over else "CCCC",
            plant=well,
        )


def heights(last: date) -> Iterator[Row]:
    """A hamlet: three samples in the year, and most substances not looked for."""
    balance = "Equilibre calcocarbonique 0/1/2/3/4"
    soft: Line = (
        "CALCOC2",
        balance,
        "Eau agressive",
        "SANS OBJET",
        "",
        ">=1 et <=2 SANS OBJET",
    )
    acid: Line = ("PH", "pH", "6,3", "unité pH", "", ">=6,5 et <=9 unité pH")
    for turn, days in enumerate((104, 218, 335)):
        lines = [*germs(), nitrates("4,1"), acid]
        flags = "CCCN"
        yield from sample(
            HEIGHTS,
            f"D40{turn}",
            last - timedelta(days=days),
            [*lines, soft] if turn == 1 else lines,
            conclusion=SOFT,
            flags=flags,
        )
    day = last - timedelta(days=1130)
    yield from sample(
        HEIGHTS, "D410", day, [*pesticides("<0,020", "<SEUIL"), *others()]
    )


def sheet(network: str, today: date) -> Sheet | None:
    """The sheet of one of LINKS, as if it had been asked today."""
    last = today - LATE
    rows = list((valley if network == VALLEY else heights)(last))
    newest = max(date.fromisoformat(row["date_prelevement"][:10]) for row in rows)
    results = Results(network)
    results.add(rows)
    return make_sheet(results, newest - PERIOD, newest - HISTORY)
