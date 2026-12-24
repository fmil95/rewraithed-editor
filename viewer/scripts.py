"""Events: what happens in a room, and the scripts that make it happen.

An event has a list of things (objects, triggers, paths...) and some actions.
An action is a script, and a condition is one too. The game goes through the
actions each frame. A condition that is true starts the next script behind it.
A script without a condition starts always.

A script is a row of 16-bit words for a stack: what to push, then what to do
with it. statements() writes it as a person would:

    GAME.CAMERA.SPLINE0 = campath #29

A word without a name is its number, <8>. Nothing is left out. The words are
those of EVENT_ParseOpcode, the operators of EVENT_CompareOperandsWithOperation.
"""

import struct
from dataclasses import dataclass
from typing import List, Optional, Tuple

ATTRIBUTES = [""] + """
TIME TIMEOFDAY VARIABLE DESTROY POSITION X Y Z ROTATION HIDE UNHIDE SPLINE START STOP KEYFRAME MODE DIRECTION
WATERSTATUS MODE_STATUS SPECTRAL MATERIAL MAXKEYFRAMES SPHERE CYLINDER BOX CALL KEYPAD PLAYTO ANIMATE ANIMATION
SETCLIP SETACTION ANITEXTURE FORWARD BACKWARD SWITCHON SWITCHOFF DISABLE ENABLE FRAME PLAY PLAYLOOP ON MOVEZ MOVEZSNAP
WATERMOVEZ WATERMOVEZSNAP MOVESNAP TIMER CROSSED SETPIECE NODRAW NOCOLLIDE PUSH STARTEFFECT SPECIALINFO CONSTRICT
CLOCKWISE COUNTERCLOCKWISE ATTACKED MILTIME INTRO INTRODUCED BOOST WATERLEVEL CAMERA SMOOTH SPLINE0 SPLINE1 TILT
DISTANCE RESTOREMODE SETFOCUS SCREENWIPE MOVETOPOS SETPOSITION SETROTATION STOPCONTROL STARTCONTROL MOVETOROT
STARTALLMONSTERCONTROL STOPALLMONSTERCONTROL LOOKAT STOPLOOKAT GRAVITY STARTVERTEXMORPH STOPVERTEXMORPH SNOW RAIN
RANDOM LIGHTGROUP SPECTRALLIGHTGROUP SHAKE STARTBURN STOPBURN SOFTX SOFTY SOFTZ TABLE INDEX HOSTINSTANCE INTERPFRAMES
USEFLOORLIGHTING ROLL MOVETOROLL FORCED SET SETSLIDEANGLE RESETSLIDEANGLE GOTOUNDERWORLD ENABLEABILITY FOGFAR FOGNEAR
ANIMTOPOS SUNLIGHT DRAINENERGY CINEMATICDONE VOICEPLAY VOICEVOL VOICEISDONE INTERACTED INTERACTEDAUX ROTATETOWARD
CHANGEMANA AMPLIFIEDFORCED SOUND SET_VOLUME SET_PITCH MOVEVOLUME MOVEPITCH MODULATE SPEED ROT_SPEED SKIP_PUPPET_SHOW
SETMUSICMODIFIER RESETMUSICMODIFIER ABILITY NOREGEN DEAD GLIDESPEED SOUNDALARM SHOWHINT SWITCHTURNINGON
SWITCHTURNINGOFF ENDGAMENOW DESTROYED STOPHINT HINTTIME FIRE PLAYMOVIE INUNIT HASVOICESTARTED ONGROUND PLAYEREVENT
PLAYEREVENTHISTORY KILLSPFCHINT CURRENTHINT GLYPH_MENU_OPEN FULL_HEALTH SLUAGH_SUCKABLE HOLDING_ID PAD_SHOCK KAIN_ZAP
KAIN_ZAPSTOP NOKEYPADINPUT DEADORDESTROYED DYING WAITFORVOICEDONE RAZ_HEALTH RAZ_MANA""".split()
# the words of data behind an attribute (MoveCodeStreamExtra)
DATA = {"VARIABLE": 1, "TIMER": 1, "MOVEZSNAP": 1, "WATERMOVEZSNAP": 1, "MOVETOROLL": 1, "SOUND": 1, "SPHERE": 1,
        "MOVEZ": 2, "WATERMOVEZ": 2, "SCREENWIPE": 2, "RANDOM": 2, "SHAKE": 2, "SETCLIP": 2, "CYLINDER": 2,
        "SET_VOLUME": 2, "SET_PITCH": 2, "BOX": 3, "PAD_SHOCK": 4}
THING, ATTRIBUTE, END, NUMBER, FOUND = 1, 2, 5, 12, 30
OPERATORS = {3: "=", 4: "==", 13: "+", 14: "-", 15: "*", 16: "/", 19: ">", 20: ">=", 21: "<", 22: "<=", 23: "!=",
             24: "%", 32: "&"}
STEPS = {17: "++", 18: "--"}
WORDS = {28: "GAME", 29: "PLAYER", 31: "ONCE"}
CONDITION, ACTION = (6, 7), (8, 9)          # the first and the last word of a script, which do nothing

# what a thing of an event is
OBJECT, NAMED, EVENT, GROUP, ROOM, TRIGGER, EFFECT = range(1, 8)
KINDS = {OBJECT: "object", EVENT: "event", GROUP: "group", TRIGGER: "trigger", EFFECT: "effect"}
ANY_ROOM = 63
# the game's own triggers: their number for a script, and their name
MOMENTS = {-1: "Start", -2: "Shift to spectral", -3: "Shift to material", -4: "Room loaded", -5: "Room entered"}

BROKEN = (ValueError, IndexError, TypeError, struct.error)     # what a bad pointer or count raises


@dataclass
class Event:
    number: int
    offset: int
    things: List[Tuple[int, object, int]]       # what it is, its number or name, the number of its room
    actions: List[Tuple[Optional[tuple], Optional[tuple]]]      # (condition, script) as words


def read(level, problems):
    """The Events of a room. One that cannot be read is a line in `problems`."""
    d, out = level.drm, []
    top = d.ptr(0xDC)
    count = d.s32(top) if top is not None else 0
    if not 0 <= count <= len(d) // 4:
        problems.append("events: %d of them" % count)
        return out
    for i in range(count):
        at = d.ptr(top + 4 + 4 * i)
        number = "at 0x%x" % (at or 0)
        try:
            number = d.s16(at)
            out.append(_event(d, at, number))
        except BROKEN as e:
            problems.append("event %s: %s" % (number, e))
    return out


def _event(d, at, number):
    count, actions = d.s16(at + 2), d.body[at + 4]
    lists = [d.ptr(at + o) for o in (0x10, 0x14, 0x18)]
    if not 0 <= count <= len(d) // 4 or count and lists[0] is None:
        raise ValueError("%d things" % count)

    def words(first, i):
        p = d.ptr(first + 4 * i) if first is not None else None
        if p is None:
            return None
        n = d.u16(p)
        return d.unpack("%dh" % n, d.ptr(p + 4)) if n else ()

    return Event(number, at, [_thing(d, d.ptr(lists[0] + 4 * i)) for i in range(count)],
                 [(words(lists[1], i), words(lists[2], i)) for i in range(actions)])


def _thing(d, at):
    kind, number, unit = d.unpack("hhi", at)
    if kind == OBJECT:
        number = d.s32(at + 8)
    elif kind == NAMED:         # "tub?": all objects with that name
        number = d.cstr(d.ptr(at + 8), 16).split("?")[0]
    elif kind == EFFECT:
        number = d.cstr(at + 8, 12)
    return kind, number, unit


def names(event, elements, level, unit_name):
    """What an event's things are called, the keys of those that have one, and the names of those that are not there.
    `unit_name` tells a room's name from its number, or None."""
    by_id = {e.key.split("~")[0]: e for e in reversed(elements)}
    by_id.update({"object:%d" % e.props["UniqueID"]: e for e in reversed(elements) if "UniqueID" in e.props})
    texts, keys, lost = [], [], []
    for kind, number, unit in event.things:
        here, room = unit == level.streamUnitID or kind == NAMED and unit == ANY_ROOM, ""
        if not here:
            room = unit_name(unit) or ""
        where = "" if here else " in " + (room or "room %d" % unit)
        if kind == ROOM:
            texts.append("room " + (level.worldName.lower() if here else room or str(unit)))
            keys += [room + "/"] if room else []
        elif kind == NAMED:
            texts.append("any " + number + where)
            keys += [e.key for e in elements if here and e.kind == "object" and e.name == number.lower()]
        elif kind not in KINDS:
            texts.append("thing %s of type %d%s" % (number, kind, where))
        else:
            text = MOMENTS[number].lower() if kind == TRIGGER and number in MOMENTS else "%s %s" % (KINDS[kind], number)
            key = "%s:%s" % (KINDS[kind], str(number).lower())
            e = by_id.get(key) or by_id.get(key.replace("trigger", "portal")) if here else None
            if e is not None:
                texts.append(text if kind in (EVENT, GROUP, TRIGGER) else e.label)
                keys.append(e.key)
            elif here:
                texts.append(text + " (not found)")
                lost.append(text)
            else:
                texts.append(text + where)
                keys += ["%s/%s" % (room, key)] if room else []
    return texts, keys, lost


def _operand(value):
    """A value on the stack, (text, whether it is one piece), for use in a larger one."""
    return value[0] if value[1] else "(%s)" % value[0]


def statements(words, things):
    """The statements of a script, one text for each."""
    out, stack, i = [], [], 0

    def push(text, whole=True):
        stack.append((text, whole))

    while i < len(words):
        op = words[i]
        i += 1
        if op == END:
            out.append(" ".join(text for text, _ in stack) or "<empty>")
            stack = []
        elif op in (THING, NUMBER, FOUND, ATTRIBUTE) and i == len(words):       # its value is missing
            push("<%d>" % op)
        elif op == THING:
            push(things[words[i]] if 0 <= words[i] < len(things) else "<thing %d>" % words[i])
            i += 1
        elif op == NUMBER:
            push(str(words[i]))
            i += 1
        elif op == FOUND:       # the objects that a condition with "any" has found, by its line
            push("found %d" % words[i])
            i += 1
        elif op == ATTRIBUTE:
            name = ATTRIBUTES[words[i]] if 0 < words[i] < len(ATTRIBUTES) else "<%d>" % words[i]
            data = words[i + 1:i + 1 + DATA.get(name, 0)]
            i += 1 + len(data)
            text = "." + name + ("(%s)" % ", ".join(map(str, data)) if data else "")
            push(_operand(stack.pop()) + text if stack else text)
        elif op in OPERATORS and len(stack) > 1:
            b, a = stack.pop(), stack.pop()
            sides = (a[0], b[0]) if OPERATORS[op] == "=" else (_operand(a), _operand(b))
            push("%s %s %s" % (sides[0], OPERATORS[op], sides[1]), False)
        elif op in STEPS and stack:
            push(_operand(stack.pop()) + STEPS[op])
        else:
            push(WORDS.get(op) or "<%d>" % op)
    if stack:
        out.append(" ".join(text for text, _ in stack))
    return out


def text(event, things):
    """An event as text. A "when" without a "do" behind it belongs to the next "do"."""
    out = ["event %d" % event.number]
    for i, action in enumerate(event.actions):
        for title, words, (first, last) in zip(("when", "do"), action, (CONDITION, ACTION)):
            if words is None:
                continue
            if words and words[0] == first:
                words = words[2:] if words[1:2] == (END,) else words[1:]
                words = words[:-1] if words and words[-1] == last else words
            out.append("%s [%d]" % (title, i))
            out += ["    " + s for s in statements(words, things)]
    return "\n".join(out)
