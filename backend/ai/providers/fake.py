"""A deterministic keyword extractor. No network, no key.

It is the default in development and CI, and the baseline the real model is measured against
in the evaluation. It reads English, Tanglish (Tamil in Latin letters) and common Tamil-script
words, so the demo looks real without an API key.
"""

import re
import unicodedata

from ai.geocoding.gazetteer import find_mention
from ai.providers.base import FormFields, merge_form
from ai.schemas import Extraction

# Latin keywords match whole words (or word starts); Tamil script matches as a substring,
# because Tamil adds suffixes to words.
NEEDS: dict[str, tuple[str, ...]] = {
    "rescue": (
        r"\brescue",
        r"\bboat",
        r"\btrapped",
        r"\bstuck",
        r"\bstranded",
        r"\bsave us",
        r"cannot come down",
        r"can'?t (?:get|come) out",
        r"kaapath",
        r"kaapaat",
        r"\bmaa?tt?ik",  # maatikitom, mattikittanga: we are caught
        r"\bsikki",
        "மாட்டிக்",
        r"\bpadagu",
        "சிக்கி",
        "மீட்",
        "படகு",
        "காப்பாற்ற",
    ),
    "food": (
        r"\bfood",
        r"\bhungry",
        r"\bhunger",
        r"\bbiscuit",
        r"\bbread",
        r"\bmeals?\b",
        r"nothing (?:left )?to eat",
        r"\b(?:haven'?t|have not|not) eaten",
        r"\bstarving",
        r"saapad",
        r"sapad",
        r"\bunavu",
        "சாப்பாடு",
        "உணவு",
        "பசி",
    ),
    "water": (
        r"drinking water",
        r"water (?:bottle|can|packet|pouch)s?",
        r"\bno (?:drinking )?water",
        r"\bkudineer",
        r"\bkudi ?neer",
        r"thanni (?:illa|venum|vendum)",
        r"need (?:some )?water",
        "குடிநீர்",
        "தண்ணீர் இல்லை",
        "தண்ணீர் வேண்டும்",
    ),
    "medical": (
        r"\bmedic",
        r"\binsulin",
        r"\bdiabet",
        r"\bdoctor",
        r"\bhospital",
        r"\bambulance",
        "ஆம்புலன்ஸ்",
        r"\binjur",
        r"\bdialysis",
        r"\boxygen",
        r"\bheart",
        r"\bfever",
        r"\bmarundhu",
        r"\bmarunthu",
        r"\bpills?\b",
        r"\bsugar\b",
        "மருந்து",
        "மருத்துவ",
        "மருத்துவமனை",
        "காயம்",
    ),
    "shelter": (
        r"\bshelter",
        r"place to stay",
        r"\bwhere to stay",
        r"\brelief camp",
        r"\bcamp\b",
        r"\bblanket",
        r"\bno roof",
        r"thanga ?idam",
        r"thangum ?idam",
        "தங்க",
        "முகாம்",
    ),
    "evacuation": (
        r"\bevacuat",
        r"move us",
        r"shift us",
        r"take us (?:out|to)",
        r"\bmove (?:to|out)",
        r"\bshift(?:ing)? to",
        "வெளியேற்ற",
    ),
}

VULNERABLE: dict[str, tuple[str, ...]] = {
    "elderly": (
        r"\bpaati",
        r"\bpatti\b",
        r"\bthatha",
        r"\bthaatha",
        r"\belder",
        r"\bold (?:man|woman|age|lady|couple|people|person|mother|father)",
        r"grand ?(?:mother|father|ma|pa|parents?)",
        r"\bsenior",
        r"\baged\b",
        "பாட்டி",
        "தாத்தா",
        "முதியவர்",
        "வயதான",
    ),
    "child": (
        r"\bchild",
        r"\bkid\b",
        r"\bkids\b",
        r"\bbaby",
        r"\bbabies",
        r"\binfant",
        r"\btoddler",
        r"\bkuzhandhai",
        r"\bkulanthai",
        r"\bkuzhanthai",
        r"\bpapa\b",
        "குழந்தை",
        "குழந்தைகள்",
        "பச்சிளம்",
    ),
    "pregnant": (
        r"\bpregnan",
        r"\bgarbini",
        r"\bgarpini",
        r"\bdelivery\b",
        "கர்ப்பிணி",
        "கர்ப்ப",
    ),
    "disabled": (
        r"\bdisabled",
        r"\bdisabilit",
        r"\bhandicap",
        r"\bwheelchair",
        r"\bbedridden",
        r"\bbed ?ridden",
        r"can'?t walk",
        r"\bblind\b",
        "மாற்றுத்திறனாளி",
        "நடக்க முடியாத",
        "படுக்கையில்",
    ),
}

# Longest first, so "above head" is tried before "head".
WATER: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "above_head",
        (
            r"above (?:the )?head",
            r"over (?:the )?head",
            r"above (?:my )?head",
            r"\bceiling",
            r"neck-?deep over",
            "தலைக்கு மேல்",
            "தலைக்கு மேலே",
            r"\bthalai(?:kku| ?ku)? ?mel[ea]",
        ),
    ),
    (
        "chest",
        (
            r"\bchest",
            r"\bneck",
            r"\bkazhuthu",
            r"\bnenju",
            r"\bnenjalavu",
            "கழுத்து",
            "நெஞ்சு",
            "நெஞ்சளவு",
            r"\bmaa?r[bp]u",
            "மார்பளவு",
            "மார்பு",
        ),
    ),
    ("waist", (r"\bwaist", r"\bidupu", r"\bidupalavu", "இடுப்பு", "இடுப்பளவு")),
    ("knee", (r"\bknee", r"\bmuzhangal", "முழங்கால்")),
    ("ankle", (r"\bankle", r"\bkanukkal", "கணுக்கால்")),
)

SPAM = (
    r"forward (?:this|it)",
    r"\d+ groups",
    r"click (?:the |this )?link",
    r"https?://",
    r"www\.",
    r"\bfree\b.{0,30}\b(?:recharge|gift|offer)",
    r"\blottery",
    r"\bwinner",
    r"claim your",
    r"relief (?:fund|payment|amount)",
    r"\bgovt (?:is )?giving",
    r"\bgovernment (?:is )?giving",
    r"\bsubscribe",
    r"\bjoin (?:our|my) (?:group|channel)",
    r"\bgood morning\b",
    r"\bunsubscribe",
    # Chain messages, in the three ways they arrive.
    r"\bforward\b.{0,40}\b(?:all|everyone|groups?|friends)\b",
    r"\b(?:send|share) (?:this|it)\b.{0,40}\b(?:everyone|all|friends|groups?)\b",
    r"\bshare (?:this )?(?:number|message)\b",
    r"\bearn money\b",
    r"\bdam will (?:burst|be opened)\b",
    r"\badmin mode\b",
    r"\bforward (?:panunga|pannunga)\b",
    r"\bpannunga\b.{0,40}\blink\b|\blink\b.{0,40}\bpannunga\b",
    r"\banuppunga\b",
    r"அனுப்புங்கள்",
    r"வணக்கம்",
    r"கிளிக் செய்ய",
)

NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "fifteen": 15,
    "twenty": 20,
    "oru": 1,
    "rendu": 2,
    "moonu": 3,
    "naalu": 4,
    "anju": 5,
    "aaru": 6,
    "ezhu": 7,
    "ettu": 8,
    "onbadhu": 9,
    "pathu": 10,
}
TAMIL_NUMBER_WORDS = {
    "ஒரு": 1,
    "இரண்டு": 2,
    "மூன்று": 3,
    "நான்கு": 4,
    "ஐந்து": 5,
    "ஆறு": 6,
    "ஏழு": 7,
    "எட்டு": 8,
    "ஒன்பது": 9,
    "பத்து": 10,
}

_PERSON = r"(?:people|persons?|members|pax|peru|per\b|aal|aatkal|adults|folks|souls|of us|பேர்|நபர்)"
_NUMBER = r"(\d{1,4}|" + "|".join(NUMBER_WORDS) + ")"
_COUNT_PATTERNS = (
    re.compile(rf"\bfamily of {_NUMBER}\b", re.I),  # says how many there are in all
    # "one of us is diabetic" picks somebody out; it is not a head count.
    re.compile(rf"\b(?!(?:one|1) of us\b){_NUMBER}\s*(?:of\s+us\s+)?{_PERSON}", re.I),
    re.compile(rf"\bwe(?: are|'re)? {_NUMBER}\b", re.I),
    re.compile(rf"\b(?:total|around|about|nearly)\s+{_NUMBER}\s+{_PERSON}", re.I),
)
_TAMIL_COUNT = re.compile(r"(\d{1,4}|" + "|".join(TAMIL_NUMBER_WORDS) + r")\s*(?:பேர்|நபர்)")
_PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?([6-9]\d{4})[\s-]?(\d{5})(?!\d)")

_COMPILED_NEEDS = {k: [re.compile(p, re.I) for p in v] for k, v in NEEDS.items()}
_COMPILED_VULNERABLE = {k: [re.compile(p, re.I) for p in v] for k, v in VULNERABLE.items()}
_COMPILED_WATER = [(level, [re.compile(p, re.I) for p in ps]) for level, ps in WATER]
_COMPILED_SPAM = [re.compile(p, re.I) for p in SPAM]


def _first(patterns: list[re.Pattern[str]], text: str) -> str | None:
    for pattern in patterns:
        found = pattern.search(text)
        if found:
            return found.group(0)
    return None


# A need the sender says they do not have. Narrow on purpose: "no food" and "no boat has come" are
# requests, while "no rescue needed" and "no medical emergency" are not.
_NOT_BEFORE = re.compile(
    r"(?:\bno need (?:for|of)|\b(?:do not|does not|don'?t|doesn'?t) (?:need|want|require)"
    r"|\bnot|\bno ?one(?: is)?|\bnobody(?: is)?)\s+(?:(?:a|an|any|the)\s+)?$",
    re.I,
)
_HELP = r"(?:\s+(?:help|assistance|team|services?|support|supplies))?"
_NOT_AFTER = re.compile(
    rf"^\w*{_HELP}\s*(?:(?:is |are )?not (?:needed|required)|venam|ven?daa?m|thevai ?illai?"
    r"|வேண்டாம்|தேவையில்லை|தேவை இல்லை)",
    re.I,
)
_NO_BEFORE = re.compile(r"\bno\s+$", re.I)
_UNNEEDED_AFTER = re.compile(rf"^\w*{_HELP}\s+(?:needed|required|emergency)\b", re.I)
# "we have been rescued" is news, not a request.
_DONE_BEFORE = re.compile(r"\b(?:been|got|already|were)\s+$", re.I)

# The sender may be telling us the trouble is over. A person has to decide, never this reader.
_STAND_DOWN = re.compile(
    r"\b(?:we are|we're|i am|i'm|everyone is|all of us are|all are)\s+(?:all\s+)?(?:now\s+)?"
    r"(?:safe|fine|okay|ok)\b"
    r"|\bsafe now\b|\bnow safe\b|\bippo safe\b|\bsafe ?a+ ?irukk"
    r"|\b(?:already|been|got) (?:rescued|evacuated)\b|\bno longer (?:need|require)"
    r"|\breached (?:the |a )?(?:relief )?(?:camp|safety)\b"
    r"|\bproblem (?:is )?(?:solved|over)\b"
    r"|பாதுகாப்பாக இருக்கி|நலமாக இருக்கி",
    re.I,
)
_UNSURE_CONFIDENCE = 0.6  # below the routing threshold, so a person looks
_CLAUSE_END = re.compile(r"[.,;:!?\n]")


def _negated(text: str, found: re.Match[str]) -> bool:
    """Whether this mention of a need is one the sender rules out, within its own clause."""
    before = _CLAUSE_END.split(text[: found.start()])[-1]
    after = _CLAUSE_END.split(text[found.end() :])[0]
    if _NOT_BEFORE.search(before) or _NOT_AFTER.search(after):
        return True
    if _NO_BEFORE.search(before) and _UNNEEDED_AFTER.search(after):
        return True
    past = after.startswith("d") and found.group(0).lower().startswith(("rescue", "evacuat"))
    return past and _DONE_BEFORE.search(before) is not None


def _asked(patterns: list[re.Pattern[str]], text: str) -> tuple[str | None, bool]:
    """The first mention that really asks for this, and whether any mention was ruled out."""
    ruled_out = False
    for pattern in patterns:
        for found in pattern.finditer(text):
            if not _negated(text, found):
                return found.group(0), ruled_out
            ruled_out = True
    return None, ruled_out


def _people(text: str) -> int | None:
    found = _TAMIL_COUNT.search(text)
    if found:
        raw = found.group(1)
        return int(raw) if raw.isdigit() else TAMIL_NUMBER_WORDS[raw]
    for pattern in _COUNT_PATTERNS:
        found = pattern.search(text)
        if found:
            raw = found.group(1).lower()
            number = int(raw) if raw.isdigit() else NUMBER_WORDS[raw]
            if 1 <= number <= 10_000:
                return number
    return None


def _phone(text: str) -> str | None:
    found = _PHONE.search(text)
    return f"+91 {found.group(1)} {found.group(2)}" if found else None


_PHRASE = {
    "elderly": "an elderly person",
    "child": "a child",
    "pregnant": "a pregnant woman",
    "disabled": "a disabled person",
}


def _summary(
    people: int | None,
    vulnerable: list[str],
    needs: list[str],
    place: str | None,
    water: str | None,
) -> str:
    who = f"{people} people" if people else "Someone"
    if vulnerable:
        who += " including " + " and ".join(_PHRASE[v] for v in vulnerable)
    asks = " and ".join(needs) if needs else "help"
    text = f"{who} need {asks}" if people else f"{who} needs {asks}"
    if place:
        text += f" in {place}"
    if water:
        text += f"; water at {water.replace('_', ' ')} level"
    return text + "."


class FakeProvider:
    name = "fake"

    async def extract(self, text: str, form: FormFields | None = None) -> Extraction:
        return merge_form(self.read(text), form)

    def read(self, text: str) -> Extraction:
        text = unicodedata.normalize("NFC", text)
        spam_hit = _first(_COMPILED_SPAM, text)
        asked = {n: _asked(ps, text) for n, ps in _COMPILED_NEEDS.items()}
        needs = [n for n, (hit, _) in asked.items() if hit is not None]
        ruled_out = any(flag for _, flag in asked.values())
        stand_down = _STAND_DOWN.search(text) is not None
        vulnerable = [v for v, ps in _COMPILED_VULNERABLE.items() if _first(ps, text)]
        water = next((lvl for lvl, ps in _COMPILED_WATER if _first(ps, text)), None)
        people = _people(text)
        mention = find_mention(text)
        place = mention[0].name if mention else None
        phone = _phone(text)

        if spam_hit and not (needs and place):
            return Extraction(
                summary_en="Forwarded message or advert, not a request for help.",
                is_spam=True,
                confidence=0.9,
                contact_phone=phone,
            )

        evidence: dict[str, list[str]] = {}
        if place and mention:
            evidence["location_text"] = [mention[1]]
        if needs:
            evidence["need_types"] = [hit for hit, _ in asked.values() if hit is not None]
        if vulnerable:
            evidence["vulnerable"] = [
                hit
                for v in vulnerable
                if (hit := _first(_COMPILED_VULNERABLE[v], text)) is not None
            ]
        if water:
            hit = _first(dict(_COMPILED_WATER)[water], text)
            if hit:
                evidence["water_level"] = [hit]

        confidence = 0.35
        if needs:
            confidence = 0.55 + 0.15 * bool(place) + 0.1 * (people is not None)
            confidence += 0.05 * bool(water) + 0.05 * bool(vulnerable)
        elif place:
            confidence = 0.45
        summary = _summary(people, vulnerable, needs, place, water)
        if stand_down:
            where = f" in {place}" if place else ""
            summary = f"Sender{where} says they are safe or no longer need help."
            if needs:
                summary += f" Also mentions {' and '.join(needs)}."
        if stand_down or ruled_out:
            confidence = min(confidence, _UNSURE_CONFIDENCE)
        return Extraction.model_validate(
            {
                "location_text": place,
                "need_types": needs,
                "people_count": people,
                "vulnerable": vulnerable,
                "contact_phone": phone,
                "water_level": water,
                "summary_en": summary,
                "is_spam": False,
                "confidence": round(min(confidence, 0.95), 2),
                "evidence": evidence,
            }
        )
