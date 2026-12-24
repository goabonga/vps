# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The example of the page: a firm, buyers and notices that do not exist.

It needs neither the network nor the database, and goes through the real rules. The postal
codes are real, so that the distances are, but the towns are invented. The notices are in
French, in the shape of the real ones, because this is what the rules read.
"""

from datetime import UTC, datetime, time, timedelta

from vps_api.veillee.profile import Profile
from vps_api.veillee.sort import Answer, Open, sort_all
from vps_bdd.models.veillee import Content, Lot, Place

TEXT = (
    "I am a plumber and heating engineer in Angers, turnover €480,000. "
    "I work up to 35 km away. Qualibat 5112. No swimming pool."
)
PROFILE = Profile(
    trades=["plumbing"],
    postcode="49000",
    town="Angers",
    radius=35,
    turnover=480_000,
    qualifications=["Qualibat 5112"],
    refused=["swimming pool"],
)


def _lots(where: Place, *lots: tuple[str, str, str, int | None]) -> list[Lot]:
    return [
        {
            "number": number,
            "title": title,
            "text": "",
            "cpv": [cpv],
            "place": where,
            "amount": amount,
            "months": None,
        }
        for number, title, cpv, amount in lots
    ]


def _notice(
    number: int,
    title: str,
    buyer: str,
    where: str,
    days: int,
    lots: tuple[tuple[str, str, str, int | None], ...] = (),
    corrections: list[dict[str, str]] | None = None,
    **values: object,
) -> Open:
    place: Place = {"text": where, "postcode": where[:5]}
    content: Content = {
        "text": "",
        "cpv": [],
        "place": place,
        "buyer": place,
        "amount": None,
        "months": None,
        "split": bool(lots),
        "lots": _lots(place, *lots),
        "restricted": False,
        "reserved": False,
        "framework": False,
        "capacity": [],
        "criteria": "",
        "visit": "",
        "documents": "",
    }
    content.update(values)  # type: ignore[typeddict-item]
    today = datetime.now(UTC).date()
    return Open(
        id=f"00-{number}",
        title=title,
        buyer=buyer,
        published=today - timedelta(days=3 + number % 9),
        deadline=datetime.combine(today + timedelta(days=days + 1), time(11), UTC),
        departments=[where[:2]],
        content=content,
        corrections=list(corrections or []),
    )


def notices() -> list[Open]:
    today = datetime.now(UTC).date()
    visit = today + timedelta(days=8)
    moved = today + timedelta(days=19)
    school = (
        ("1", "Démolition - Gros œuvre", "45262522", 142_000),
        ("2", "Charpente bois - Couverture ardoise", "45261100", 88_000),
        ("3", "Menuiseries extérieures aluminium", "45421000", 97_000),
        ("4", "Plâtrerie - Isolation - Faux plafonds", "45410000", 54_000),
        ("5", "Électricité courants forts et faibles", "45311000", 61_000),
        ("6", "Plomberie - Chauffage - Ventilation", "45330000", 118_000),
        ("7", "Peinture - Sols souples", "45442100", 39_000),
    )
    return [
        _notice(
            101,
            "Rénovation énergétique de l'école des Trois Moulins",
            "Commune de Val-Lorème",
            "49130 Val-Lorème",
            23,
            school,
            visit="Une visite du site est obligatoire avant le "
            f"{visit:%d/%m/%Y}, sur rendez-vous avec les services techniques.",
            capacity=[
                "Liste des travaux exécutés au cours des cinq dernières années",
                "Déclaration concernant le chiffre d'affaires des trois derniers exercices",
                "Lot 6 : Qualibat 5112 ou équivalent",
            ],
            criteria="Prix : 50 %\nValeur technique, sur la base du mémoire : 50 %",
            months=7,
        ),
        _notice(
            102,
            "Aménagement d'un cabinet médical dans l'ancien presbytère",
            "Commune de Brissol-sur-Aubance",
            "49320 Brissol-sur-Aubance",
            17,
            (
                ("1", "Maçonnerie", "45262522", None),
                ("2", "Cloisons - Doublages", "45410000", None),
                ("3", "Plomberie sanitaires", "45330000", None),
                ("4", "Électricité", "45311000", None),
                ("5", "Peinture", "45442100", None),
            ),
            text="Le lot 3 fait suite à une première consultation, infructueuse.",
            amount=210_000,
            criteria="Prix des prestations : 60 %\nMémoire technique : 40 %",
            capacity=["Attestation d'assurance décennale en cours de validité"],
        ),
        _notice(
            103,
            "Entretien et dépannage des installations de chauffage des logements",
            "Habitat des Deux Rives",
            "49100 Angers",
            31,
            amount=360_000,
            months=36,
            framework=True,
            visit="La visite des chaufferies est facultative.",
            criteria="Prix : 40 %\nValeur technique : 40 %\nDélai d'intervention : 20 %",
        ),
        _notice(
            104,
            "Extension de la salle polyvalente",
            "Commune de Saint-Aubry-la-Plaine",
            "49500 Saint-Aubry-la-Plaine",
            26,
            (
                ("1", "Gros œuvre", "45262522", None),
                (
                    "2",
                    "Lots techniques : CVC, plomberie, électricité",
                    "45330000",
                    None,
                ),
            ),
        ),
        _notice(
            105,
            "Restructuration de la cuisine centrale",
            "Syndicat des Repas du Loir",
            "49140 Mareil-les-Vignes",
            21,
            (
                ("1", "Équipements de cuisine", "39220000", 190_000),
                ("2", "Fluides : plomberie, ventilation, gaz", "45330000", 275_000),
            ),
        ),
        _notice(
            106,
            "Réfection des vestiaires du stade municipal",
            "Commune de Trélanges",
            "49480 Trélanges",
            5,
            (
                ("1", "Carrelage - Faïence", "45431000", 24_000),
                ("2", "Plomberie - Eau chaude sanitaire", "45330000", 46_000),
            ),
            corrections=[
                {
                    "notice": "00-206",
                    "published": today.isoformat(),
                    "text": "Date limite de réception des offres : lire "
                    f"{moved:%d/%m/%Y} à 12 h 00.",
                    "latest": moved.isoformat(),
                }
            ],
        ),
        _notice(
            107,
            "Remplacement de la chaufferie de l'internat",
            "Lycée agricole du Haut-Layon",
            "49310 Haut-Layon",
            28,
            amount=152_000,
            capacity=["Qualification RGE Qualibois exigée, ou équivalente"],
        ),
        # Left out for one reason.
        _notice(
            108,
            "Création de sanitaires publics place du Marché",
            "Commune de Chênebourg",
            "49300 Chênebourg",
            24,
            amount=74_000,
        ),
        _notice(
            109,
            "Rénovation du chauffage de la médiathèque",
            "Communauté de communes du Pays de Sablette",
            "72300 Sablette",
            19,
            amount=98_000,
        ),
        _notice(
            110,
            "Modernisation du réseau de chaleur du quartier Nord",
            "Métropole d'Anjou-Loire",
            "49000 Angers",
            37,
            (
                ("1", "Terrassement - Réseaux", "45232140", 1_900_000),
                ("2", "Sous-stations de chauffage", "45331100", 1_250_000),
            ),
        ),
        _notice(
            111,
            "Traitement d'air et plomberie de la piscine des Trois Rivières",
            "Communauté de communes des Trois Rivières",
            "49070 Beauvallon",
            22,
            amount=130_000,
        ),
        _notice(
            112,
            "Remplacement des chaudières de la mairie",
            "Commune de Verneuil-le-Loir",
            "49125 Verneuil-le-Loir",
            1,
            amount=41_000,
        ),
        _notice(
            113,
            "Construction d'une maison des associations",
            "Commune de Saint-Lambin",
            "49170 Saint-Lambin",
            29,
            text="Marché unique, tous corps d'état : gros œuvre, charpente, couverture, "
            "électricité, plomberie, peinture.",
            amount=690_000,
        ),
        # Without a lot of the trade.
        _notice(
            114,
            "Réfection de la rue des Tilleuls",
            "Commune de Val-Lorème",
            "49130 Val-Lorème",
            20,
            (
                ("1", "Voirie", "45233140", None),
                ("2", "Espaces verts", "45112700", None),
            ),
        ),
        _notice(
            115,
            "Ravalement des façades de la résidence du Parc",
            "Habitat des Deux Rives",
            "49100 Angers",
            27,
        ),
        _notice(
            116,
            "Remplacement de l'éclairage du gymnase",
            "Commune de Trélanges",
            "49480 Trélanges",
            18,
        ),
        _notice(
            117,
            "Couverture de l'église Saint-Aubry",
            "Commune de Saint-Aubry-la-Plaine",
            "49500 Saint-Aubry-la-Plaine",
            40,
            (
                ("1", "Charpente", "45261100", None),
                ("2", "Couverture ardoise", "45261210", None),
            ),
        ),
        _notice(
            118,
            "Entretien des espaces verts communaux",
            "Commune de Chênebourg",
            "49080 Chênebourg",
            16,
            reserved=True,
        ),
        _notice(
            119,
            "Peinture des salles de classe",
            "Commune de Brissol-sur-Aubance",
            "49320 Brissol-sur-Aubance",
            12,
        ),
        _notice(
            120,
            "Mise en accessibilité de la mairie",
            "Commune de Mareil-les-Vignes",
            "49140 Mareil-les-Vignes",
            25,
            (
                ("1", "Maçonnerie", "45262522", None),
                ("2", "Menuiserie", "45421000", None),
                ("3", "Ascenseur", "45313100", None),
            ),
        ),
    ]


def answer() -> Answer:
    every = notices()
    return sort_all(every, PROFILE, len(every))
