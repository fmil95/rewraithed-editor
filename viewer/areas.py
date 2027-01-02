"""A build's rooms, sorted into the areas of the game.

A room's name is its area's code and a number: mrlock2. The names of the areas
are those of the game's own level select (DEBUG.c), and of the port's launcher
for the Lost Levels. The ways of the Tomb of the Seven and of the Sunlight
Glyph belong to the area that their doorways lead to. The hub, its halls and the
exit are the E3 demo's own. Any other area keeps its code.
"""

import re

OTHER = "Other rooms"       # areas of a single room that have no name
NAMES = {
    "add": "Tomb of the Seven", "aluka": "Aluka", "boss": "Tomb of the Seven", "cathy": "Silenced Cathedral",
    "chapel": "Tomb of the Seven", "chrono": "Chronoplast", "city": "City", "cliff": "Cliffs",
    "conect": "Tomb of the Seven", "conecta": "Tomb of the Seven", "conectb": "Tomb of the Seven",
    "conectc": "Tomb of the Seven", "conectd": "Tomb of the Seven", "conecte": "Tomb of the Seven", "exit": "E3 Hub",
    "fill": "Sunlight Glyph", "filtuna": "Sunlight Glyph", "filtunb": "Sunlight Glyph", "fire": "Dark Eden",
    "forge": "Forges", "gasrm": "Sunlight Glyph", "gastuna": "Sunlight Glyph", "gastunb": "Sunlight Glyph",
    "hall": "E3 Hub", "htorm": "Sunlight Glyph", "hub": "E3 Hub", "huba": "Hub A", "hubb": "Hub B",
    "intvaly": "Sunlight Glyph", "lair": "Smokestack", "mrlock": "Morlock", "nighta": "Ash Village",
    "nightb": "Ash Village", "oracle": "Oracle's Cave", "out": "Skinner", "pillar": "Tomb of the Seven",
    "pillars": "Pillars", "piston": "Sunlight Glyph", "retreat": "Retreat", "skinnr": "Skinner", "stone": "Stone Glyph",
    "sunrm": "Sunlight Glyph", "tomb": "Tomb of the Seven", "tompil": "Pillars", "tower": "Water Glyph",
    "train": "Training", "treat": "Retreat", "under": "Underworld", "undrct": "Undercity",
}


def groups(units, search=""):
    """[(area, [(code, [units])])] of units in order: the areas with a name, those with a code, then OTHER.
    `search`: only the units with this text in their own name or in their area's."""
    codes = {}
    for unit in units:
        codes.setdefault(re.match(r"\D*", unit).group(), []).append(unit)
    found, text = {}, search.strip().lower()
    for code, mine in sorted(codes.items()):
        name = NAMES.get(code) or (code if len(mine) > 1 else OTHER)
        if text not in name.lower():
            mine = [u for u in mine if text in u]
        if mine:
            found.setdefault(name, []).append((code, mine))
    named = set(NAMES.values())
    return sorted(found.items(), key=lambda g: (g[0] == OTHER, g[0] not in named, g[0]))
