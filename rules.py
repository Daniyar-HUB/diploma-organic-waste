"""Қалдық түрлері, пайдалану бағыттары және ветеринарлық-санитарлық ережелер.

Әр қалдық түрі үшін рұқсат етілген пайдалану бағыттары анықталады.
Мысалы, пісірілген тамақ пен ет қалдықтары мал азығына берілмейді —
олар тек компост немесе биогаз өндірісіне жіберіледі.
"""

USES = {
    "feed": "Мал/құс азығы",
    "compost": "Компост",
    "vermi": "Вермикомпост (құрт)",
    "biogas": "Биогаз",
}

# code: (атауы, рұқсат етілген бағыттар, сақталу мерзімі сағатпен, ескертпе)
WASTE_TYPES = {
    "veg": ("Шикі көкөніс пен жеміс қалдықтары", {"feed", "compost", "vermi", "biogas"}, 48,
            "Шіріген бөліктері мал азығына жарамайды"),
    "bread": ("Нан және ұн өнімдері", {"feed", "compost", "biogas"}, 72,
              "Зең басқан нан мал азығына берілмейді"),
    "coffee": ("Кофе тұнбасы", {"compost", "vermi"}, 168, "Компост пен құрттарға жақсы субстрат"),
    "cooked": ("Пісірілген тамақ қалдықтары (етсіз)", {"compost", "biogas"}, 24,
               "Санитарлық талаптар бойынша мал азығына берілмейді"),
    "meat": ("Ет және балық қалдықтары", {"biogas"}, 12, "Тек биогаз қондырғысына, тасымалдау салқын түрде"),
    "dairy": ("Мерзімі өткен сүт өнімдері", {"compost", "biogas"}, 24, "Қаптамасынан бөлек тапсырылады"),
    "eggshell": ("Жұмыртқа қабығы", {"feed", "compost"}, 168, "Құс азығына кептіріліп, ұнтақталады"),
    "oil": ("Пайдаланылған тамақ майы", {"biogas"}, 720, "Жабық ыдыста, су қоспай тапсырылады"),
}

FARM_KINDS = {
    "livestock": ("Мал шаруашылығы", {"feed"}),
    "poultry": ("Құс шаруашылығы", {"feed"}),
    "compost": ("Компост өндірісі", {"compost"}),
    "vermi": ("Вермикомпост өндірісі", {"vermi", "compost"}),
    "biogas": ("Биогаз қондырғысы", {"biogas"}),
}


def waste_name(code: str) -> str:
    return WASTE_TYPES.get(code, (code,))[0]


def allowed_uses(code: str) -> set[str]:
    return set(WASTE_TYPES.get(code, ("", set()))[1])


def farm_uses(kind: str) -> set[str]:
    return set(FARM_KINDS.get(kind, ("", set()))[1])


def compatible_uses(waste_code: str, farm_kind: str) -> set[str]:
    """Қалдықты осы шаруашылық қандай бағытта заңды түрде пайдалана алады."""
    return allowed_uses(waste_code) & farm_uses(farm_kind)


def is_compatible(waste_code: str, farm_kind: str, accepted: set[str]) -> bool:
    return waste_code in accepted and bool(compatible_uses(waste_code, farm_kind))
