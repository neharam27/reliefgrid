"""The content of the demo data set. Everything here is invented; phone numbers are fake."""

from dataclasses import dataclass

from app.db.models import RequestStatus, UrgencyLevel, UserRole

ORGANIZATIONS = (
    "Chennai Flood Relief Network",
    "Adyar Volunteers Collective",
    "Coastal Response Trust",
)


@dataclass(frozen=True)
class Account:
    email: str
    name: str
    role: UserRole
    area: str | None = None
    capabilities: tuple[str, ...] = ()
    organization: int = 0


_STAFF = (
    Account("admin@demo", "Demo Admin", UserRole.ADMIN),
    Account("coord@demo", "Demo Coordinator", UserRole.COORDINATOR),
    Account("camp@demo", "Demo Camp Manager", UserRole.CAMP_MANAGER),
)

_NAMED_VOLUNTEERS = (
    Account("boat@demo", "Arun (boat)", UserRole.VOLUNTEER, "Velachery", ("boat", "swimmer")),
    Account("van@demo", "Meena (van)", UserRole.VOLUNTEER, "Tambaram", ("vehicle",)),
    Account("walk@demo", "Karthik (on foot)", UserRole.VOLUNTEER, "Saidapet", ("foot",)),
)

_VOLUNTEER_NAMES = (
    "Divya", "Suresh", "Lakshmi", "Vignesh", "Priya", "Manoj", "Kavitha", "Ramesh",
    "Anitha", "Senthil", "Revathi", "Prakash", "Deepa", "Ganesh", "Saranya", "Bala",
    "Nithya", "Harish", "Janani", "Mohan", "Swathi", "Ashwin",
)  # fmt: skip
_VOLUNTEER_AREAS = (
    "Pallikaranai", "Mudichur", "Perumbakkam", "Semmencherry", "Kotturpuram", "Madipakkam",
    "Manali", "Ennore", "Thoraipakkam", "Perungudi", "Adyar", "Vyasarpadi", "Pulianthope",
    "Thiruvottiyur", "Mugalivakkam", "T Nagar", "Anna Nagar", "Porur", "Kolathur",
    "Mylapore", "Sholinganallur", "Ekkatuthangal",
)  # fmt: skip
_CAPABILITY_SETS = (("vehicle",), ("foot",), ("boat",), ("foot", "medical"), ("swimmer",))

ACCOUNTS = (
    *_STAFF,
    *_NAMED_VOLUNTEERS,
    *(
        Account(
            f"vol{number:02d}@demo",
            name,
            UserRole.VOLUNTEER,
            area,
            _CAPABILITY_SETS[number % len(_CAPABILITY_SETS)],
            organization=number % len(ORGANIZATIONS),
        )
        for number, (name, area) in enumerate(
            zip(_VOLUNTEER_NAMES, _VOLUNTEER_AREAS, strict=True), start=4
        )
    ),
)

# (area, kind of building, capacity, percent occupied, open)
CAMPS = (
    ("Velachery", "Corporation School", 250, 72, True),
    ("Pallikaranai", "Community Hall", 180, 100, True),
    ("Mudichur", "Government High School", 300, 64, True),
    ("Tambaram", "Marriage Hall", 220, 35, True),
    ("Perumbakkam", "Housing Board School", 400, 91, True),
    ("Semmencherry", "Community Centre", 150, 48, True),
    ("Saidapet", "Corporation School", 200, 100, True),
    ("Kotturpuram", "Library Hall", 90, 55, True),
    ("Manali", "Higher Secondary School", 260, 22, True),
    ("Ennore", "Fishermen Community Hall", 140, 93, True),
    ("Madipakkam", "Marriage Hall", 160, 40, True),
    ("Thoraipakkam", "College Auditorium", 350, 18, True),
    ("Sholinganallur", "Government School", 240, 57, True),
    ("Adyar", "Community Hall", 120, 0, False),
    ("Ashok Nagar", "Corporation School", 180, 33, True),
    ("Kodambakkam", "Trust Hall", 100, 76, True),
    ("Vyasarpadi", "Government School", 280, 88, True),
    ("Pulianthope", "Community Hall", 190, 61, True),
    ("Thiruvottiyur", "Marriage Hall", 210, 29, True),
    ("Porur", "High School", 170, 12, True),
)

# item -> low-stock threshold
INVENTORY = {"food_packets": 100, "water_litres": 200, "medicine_kits": 10, "blankets": 30}


@dataclass(frozen=True)
class Scenario:
    text: str  # {area} is filled in, {area_ta} with its Tamil spelling
    summary_en: str
    need_types: tuple[str, ...]
    vulnerable: tuple[str, ...]
    people_count: int | None
    water_level: str | None
    urgency: UrgencyLevel
    reasons: tuple[str, ...]


SCENARIOS = (
    Scenario(
        "{area} 3rd street water chest level, paati 2nd floor la irukanga, no food since morning",
        "Elderly woman upstairs with chest-level water and no food since morning.",
        ("rescue", "food"),
        ("elderly",),
        1,
        "chest",
        UrgencyLevel.CRITICAL,
        (
            "R2: water at chest level or above",
            "R3: rescue need + elderly present",
            "R4: rescue needed",
            "R8: basic needs + elderly present",
        ),
    ),
    Scenario(
        "{area_ta} லட்சுமி நகர், 5 பேர் மாடியில் சிக்கியுள்ளோம், ஒரு குழந்தை, தண்ணீர் கழுத்து அளவு",
        "Five people including a child trapped upstairs, water at neck level.",
        ("rescue",),
        ("child",),
        5,
        "chest",
        UrgencyLevel.CRITICAL,
        (
            "R2: water at chest level or above",
            "R3: rescue need + child present",
            "R4: rescue needed",
        ),
    ),
    Scenario(
        "Need boat urgently near {area} main road, family of 4, one of us is diabetic "
        "and out of insulin",
        "Family of four needs a boat; one diabetic is out of insulin.",
        ("rescue", "medical"),
        (),
        4,
        None,
        UrgencyLevel.HIGH,
        ("R4: rescue needed", "R5: medical need"),
    ),
    Scenario(
        "Elderly man alone near {area} bus stop, water entering ground floor, needs medicines",
        "Elderly man alone with water entering the house, needs medicines.",
        ("medical",),
        ("elderly",),
        1,
        "knee",
        UrgencyLevel.CRITICAL,
        ("R1: medical need + elderly present", "R5: medical need"),
    ),
    Scenario(
        "{area} la 12 peru school maadila irukom, saapadu thanni venum",
        "Twelve people on a school upper floor need food and water.",
        ("food", "water"),
        (),
        12,
        None,
        UrgencyLevel.HIGH,
        ("R7: large group (12 people)", "R9: basic needs only"),
    ),
    Scenario(
        "{area_ta} பகுதியில் குடிநீர் மற்றும் உணவு தேவை, 3 பேர்",
        "Three people need drinking water and food.",
        ("food", "water"),
        (),
        3,
        None,
        UrgencyLevel.MEDIUM,
        ("R9: basic needs only",),
    ),
    Scenario(
        "{area} bridge kitta garbini ponnu irukanga, hospital ku kootitu poganum",
        "Pregnant woman near the bridge needs to be taken to hospital.",
        ("medical", "evacuation"),
        ("pregnant",),
        2,
        None,
        UrgencyLevel.CRITICAL,
        ("R1: medical need + pregnant present", "R5: medical need"),
    ),
    Scenario(
        "Water at waist level on our street in {area}, 6 of us need to move to a shelter",
        "Six people with waist-level water need to move to a shelter.",
        ("evacuation", "shelter"),
        (),
        6,
        "waist",
        UrgencyLevel.HIGH,
        ("R6: water at waist level",),
    ),
    Scenario(
        "{area}: need blankets and a place to stay tonight, 2 people",
        "Two people need blankets and a place to stay.",
        ("shelter",),
        (),
        2,
        None,
        UrgencyLevel.MEDIUM,
        ("R9: basic needs only",),
    ),
    Scenario(
        "Power is out in {area}, is there a relief camp open nearby?",
        "Power outage; asking whether a relief camp is open nearby.",
        (),
        (),
        None,
        None,
        UrgencyLevel.LOW,
        ("R10: no other rule matched",),
    ),
)

SPAM_TEXT = "Forward this to 10 groups!! Govt giving 5000 rs flood relief click link"

REQUEST_AREAS = (
    "Velachery", "Pallikaranai", "Mudichur", "Tambaram", "Perumbakkam", "Semmencherry",
    "Saidapet", "Kotturpuram", "Manali", "Ennore", "Madipakkam",
)  # fmt: skip

# Forty requests: thirty-seven ordinary ones, one spam, and two duplicates of open ones.
STATUS_PLAN = (
    *(RequestStatus.NEEDS_REVIEW,) * 8,
    *(RequestStatus.OPEN,) * 14,
    *(RequestStatus.CLAIMED,) * 5,
    *(RequestStatus.EN_ROUTE,) * 3,
    *(RequestStatus.ON_SITE,) * 2,
    *(RequestStatus.RESOLVED,) * 4,
    RequestStatus.UNREACHABLE,
)
DUPLICATED_OPEN_INDEXES = (8, 9)  # positions in STATUS_PLAN that each get one duplicate
