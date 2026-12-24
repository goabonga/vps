# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The starter list: common ingredients, and the allergens that they usually hold.

It was written for this application from the annex II of the regulation (EU) 1169/2011.
It only makes suggestions: the person who reads the label of the product decides, and an
ingredient stays to confirm until then.
"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache

from vps_api.quatorze.allergens import missing, ordered


@dataclass(frozen=True)
class Entry:
    """read_label: its composition depends on the brand, so that the label may say more."""

    name: str
    contains: tuple[str, ...] = ()
    read_label: bool = False


# name | what it usually holds. A "?" at the end: read the label.
_LIST = """
wheat flour | gluten:wheat
spelt flour | gluten:wheat
rye flour | gluten:rye
buckwheat flour | ?
corn flour | ?
rice flour | ?
chickpea flour | ?
lupin flour | lupin
chestnut flour | ?
wheat semolina | gluten:wheat
bulgur | gluten:wheat
couscous | gluten:wheat
seitan | gluten:wheat ?
oat flakes | gluten:oats
pearl barley | gluten:barley
barley malt | gluten:barley
beer | gluten:barley ?
bread | gluten:wheat ?
sandwich bread | gluten:wheat ?
burger bun | gluten:wheat ?
brioche | gluten:wheat eggs milk ?
breadcrumbs | gluten:wheat ?
dried pasta | gluten:wheat ?
fresh pasta | gluten:wheat eggs ?
puff pastry | gluten:wheat ?
shortcrust pastry | gluten:wheat ?
pizza dough | gluten:wheat ?
rice noodles | ?
rice |
quinoa | ?
polenta | ?
cornflour | ?
egg | eggs
egg white | eggs
egg yolk | eggs
mayonnaise | eggs mustard ?
milk | milk
milk powder | milk
butter | milk
clarified butter | milk
crème fraîche | milk
cream | milk
ice cream | milk ?
yogurt | milk ?
fromage blanc | milk
cheese | milk
grated cheese | milk
mascarpone | milk
mozzarella | milk
parmesan | milk eggs ?
ricotta | milk
goat cheese | milk
feta | milk
comté | milk
emmental | milk
roquefort | milk
margarine | ?
soy drink | soybeans
coconut milk | sulphites ?
almond drink | nuts:almond
oat drink | gluten:oats
tofu | soybeans
tempeh | soybeans
edamame | soybeans
miso | soybeans ?
soy sauce | soybeans gluten:wheat ?
tamari | soybeans ?
soy lecithin | soybeans
oyster sauce | molluscs soybeans gluten:wheat ?
teriyaki sauce | soybeans gluten:wheat ?
fish sauce | fish
Worcestershire sauce | fish gluten:barley ?
ketchup | ?
mustard | mustard sulphites ?
mustard seeds | mustard
vinaigrette | mustard sulphites ?
wine vinegar | sulphites ?
balsamic vinegar | sulphites ?
cider vinegar | ?
white wine | sulphites ?
red wine | sulphites ?
cider | sulphites ?
port | sulphites ?
cognac | ?
rum | ?
salmon | fish
smoked salmon | fish
tuna | fish
cod | fish
salt cod | fish
sardine | fish
anchovy | fish
mackerel | fish
trout | fish
sea bass | fish
sea bream | fish
coley | fish
fish stock | fish ?
fish roe | fish ?
surimi | fish eggs gluten:wheat ?
prawn | crustaceans
king prawn | crustaceans
langoustine | crustaceans
lobster | crustaceans
crab | crustaceans
crayfish | crustaceans
lobster bisque | crustaceans ?
mussel | molluscs
oyster | molluscs
scallop | molluscs
whelk | molluscs
clam | molluscs
squid | molluscs
cuttlefish ink | molluscs ?
cuttlefish | molluscs
octopus | molluscs
snail | molluscs
beef |
minced beef | ?
veal |
pork |
lamb |
chicken |
duck |
turkey |
rabbit |
bacon bits | ?
cooked ham | ?
cured ham | ?
chorizo | ?
sausage | ?
merguez | ?
dry sausage | ?
foie gras | ?
black pudding | ?
peanut | peanuts
peanut butter | peanuts ?
peanut oil | peanuts
almond | nuts:almond
ground almonds | nuts:almond
marzipan | nuts:almond ?
hazelnut | nuts:hazelnut
praline | nuts:hazelnut nuts:almond ?
chocolate spread | nuts:hazelnut milk soybeans ?
walnut | nuts:walnut
walnut oil | nuts:walnut
cashew nut | nuts:cashew
pecan nut | nuts:pecan
Brazil nut | nuts:brazil
macadamia nut | nuts:macadamia
pistachio | nuts:pistachio
coconut | ?
nutmeg | ?
chestnut |
pine nut | ?
pesto | milk nuts:cashew ?
sesame seeds | sesame
sesame oil | sesame
tahini | sesame
hummus | sesame ?
gomashio | sesame
sunflower seeds | ?
pumpkin seeds | ?
celery stick | celery
celeriac | celery
celery salt | celery
stock cube | celery ?
chicken stock | celery ?
vegetable stock | celery ?
veal stock | celery gluten:wheat milk ?
powdered soup | celery ?
curry powder | mustard celery ?
ras el hanout | ?
four spice mix | ?
herbes de provence | ?
spices | ?
pepper |
salt |
sugar |
icing sugar | ?
honey |
baker's yeast | ?
baking powder | ?
gelatine | ?
fish gelatine | fish
dark chocolate | soybeans ?
milk chocolate | milk soybeans ?
white chocolate | milk soybeans ?
cocoa powder | ?
vanilla |
coffee |
tea |
olive oil |
sunflower oil |
rapeseed oil |
frying oil | ?
water |
potato |
frozen fries | ?
instant mash | sulphites milk ?
tomato |
tomato sauce | ?
tomato paste | ?
onion |
fried onions | gluten:wheat ?
shallot |
garlic |
carrot |
leek |
courgette |
aubergine |
sweet pepper |
mushroom |
spinach |
green salad |
cucumber |
gherkin | sulphites mustard ?
caper | ?
olive | ?
green bean |
white bean |
lentil | ?
chickpea | ?
green pea |
sweetcorn |
avocado |
beetroot |
cabbage |
broccoli |
squash |
parsley |
basil |
coriander |
mint |
lemon |
bottled lemon juice | sulphites ?
orange |
apple |
pear |
banana |
strawberry |
raspberry |
cherry |
grape |
raisins | sulphites ?
dried apricots | sulphites ?
candied fruit | sulphites ?
jam | ?
flour | gluten:wheat ?
wheat | gluten:wheat
spelt | gluten:wheat
khorasan wheat | gluten:wheat
rye | gluten:rye
barley | gluten:barley
oats | gluten:oats
oat bran | gluten:oats
semolina | gluten:wheat ?
pasta | gluten:wheat ?
croutons | gluten:wheat ?
panko | gluten:wheat ?
wheat tortilla | gluten:wheat ?
buckwheat pancake | ?
biscuit | gluten:wheat eggs milk ?
speculoos | gluten:wheat soybeans ?
gnocchi | gluten:wheat eggs ?
ravioli | gluten:wheat eggs milk ?
custard | milk eggs ?
chestnut cream | ?
blackcurrant liqueur | ?
bechamel | gluten:wheat milk ?
cocoa butter | ?
soy milk | soybeans
rice milk | ?
gruyere | milk
camembert | milk
reblochon | milk
raclette cheese | milk
fish | fish
crustacean | crustaceans
seafood | crustaceans molluscs ?
mollusc | molluscs
scallop meat | molluscs
taramasalata | fish eggs ?
soy | soybeans
soya | soybeans
soybean | soybeans
groundnut | peanuts
satay sauce | peanuts ?
sesame | sesame
lupin | lupin
celery | celery
dried fruit and nuts | nuts sulphites ?
tree nuts | nuts
nougat | nuts:almond eggs ?
frangipane | nuts:almond eggs milk ?
wasabi | mustard ?
wine | sulphites ?
vinegar | sulphites ?
stock | celery ?
chocolate | milk soybeans ?
curry | mustard celery ?
cumin | ?
paprika | ?
"""


def _parse(line: str) -> Entry:
    name, codes = (part.strip() for part in line.split("|"))
    contains = ordered(codes.removesuffix("?").split())
    return Entry(name, tuple(contains), codes.endswith("?"))


ENTRIES = tuple(_parse(line) for line in _LIST.strip().splitlines())


def key(name: str) -> str:
    """The name without its case, its accents and its plurals: two names with the same key
    are the same ingredient."""
    name = name.lower().replace("œ", "oe").replace("æ", "ae")
    letters = unicodedata.normalize("NFKD", name)
    words = re.findall(
        r"[^\W_]+", "".join(c for c in letters if not unicodedata.combining(c))
    )
    return " ".join(map(_singular, words))


def _singular(word: str) -> str:
    """The same word for "anchovies" and "anchovy", or for "tomatoes" and "tomato"."""
    # A word of three letters keeps its end: "gas" is not a plural.
    if len(word) > 3:
        word = word.removesuffix("s")
    if len(word) > 3:
        word = re.sub("(?<=[ohx])e$", "", re.sub("ie$", "y", word))
    return word


def _padded(key: str) -> str:
    """With spaces around each word, so that only whole words are found."""
    return f" {key.replace(' ', '  ')} "


@cache
def _index() -> list[tuple[str, Entry]]:
    """Every name, the longest first."""
    index: dict[str, Entry] = {}
    for entry in ENTRIES:
        index.setdefault(_padded(key(entry.name)), entry)
    return sorted(index.items(), key=lambda item: -len(item[0]))


@dataclass(frozen=True)
class Suggestion:
    """known: the entries of the list that were found in the name."""

    contains: tuple[str, ...]
    read_label: bool
    known: tuple[Entry, ...]


def suggest(name: str) -> Suggestion:
    """What the starter list knows of this name.

    The longest entry comes first and takes its words: "cocoa butter" is not "butter". The
    words that are left may be other entries: "potato with butter" holds "butter".
    """
    left = _padded(key(name))
    known: list[Entry] = []
    for words, entry in _index():
        if words in left:
            left = left.replace(words, " | ")
            if entry not in known:
                known.append(entry)
    alone = not left.replace("|", "").strip() and len(known) == 1
    return Suggestion(
        contains=tuple(ordered(code for entry in known for code in entry.contains)),
        read_label=not alone or known[0].read_label,
        known=tuple(known),
    )


def dropped(name: str, contains: Iterable[str]) -> list[str]:
    """What the starter list expects for this name and that is not declared."""
    return missing(contains, suggest(name).contains)
