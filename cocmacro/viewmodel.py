"""Texts and states the window shows, kept free of tkinter so they can be tested."""
from cocmacro.config import Config, format_mmss

PHASES = [("search", "Buscar"), ("evaluate", "Evaluar"), ("deploy", "Desplegar"),
          ("watch", "Vigilar"), ("surrender", "Rendirse"), ("back", "Volver")]
# upgrade, wait_builder and recover happen between attacks: they have a title but are no step of the stepper
PHASE_TITLES = {"search": "Buscando aldea", "evaluate": "Evaluando aldea", "deploy": "Desplegando tropas",
                "watch": "Vigilando la batalla", "surrender": "Rindiéndose", "back": "Volviendo al pueblo",
                "upgrade": "Mejorando", "wait_builder": "Esperando un constructor libre",
                "builder_base": "Farmeando en la aldea pequeña",
                "recover": "Recuperándose de un atasco"}


def fmt_int(n: int | None) -> str:
    return "—" if n is None else f"{n:,}".replace(",", ".")


def loot_hint(value: int | None, minimum: int) -> tuple[str, str]:
    if value is None:
        return "none", ""
    if value > minimum:
        return "ok", f"supera {fmt_int(minimum)}"
    return "no", f"no llega a {fmt_int(minimum)}"


def damage_fraction(pct: int | None, threshold: int) -> float:
    if pct is None or threshold <= 0:
        return 0.0
    return min(1.0, pct / threshold)


def time_hint(cfg: Config) -> str:
    if cfg.surrender_time_s <= 0:
        return "regla del reloj desactivada"
    return f"se rinde bajo {format_mmss(cfg.surrender_time_s)}"


def state_title(mode: str, phase: str | None, missing_steps: int = 0) -> str:
    if mode == "setup":
        return f"Falta preparar {missing_steps} paso" + ("" if missing_steps == 1 else "s")
    if mode == "stopping":
        return "Parando…"
    if mode == "running":
        return PHASE_TITLES.get(phase or "", "Empezando…")
    return "Listo para atacar"


def phase_steps(phase: str | None) -> list[tuple[str, str]]:
    keys = [k for k, _ in PHASES]
    cur = keys.index(phase) if phase in keys else -1
    out = []
    for i, (_, label) in enumerate(PHASES):
        out.append((label, "todo" if cur < 0 else "done" if i < cur else "current" if i == cur else "todo"))
    return out


def chips(game: tuple[int, int] | None, missing: list[str], deployment: str | None,
          deployment_ok: bool) -> list[tuple[str, str]]:
    return [
        ("ok", f"Juego conectado · {game[0]}×{game[1]}") if game else ("bad", "Juego no encontrado"),
        ("ok", "Calibrado") if not missing else ("warn", "Sin calibrar"),
        ("ok", f"Despliegue: {deployment}") if deployment_ok and deployment else ("warn", "Sin despliegue"),
    ]


def setup_steps(missing: list[str], deployment_ok: bool) -> list[dict]:
    cal_done = not missing
    return [
        {"n": 1, "title": "Enséñale dónde están los botones", "done": cal_done, "active": not cal_done,
         "help": "Haz un ataque normal. La app te dice encima del juego qué pulsar y qué números marcar. "
                 "Verás un recuadro punteado con la zona sugerida."},
        {"n": 2, "title": "Graba cómo despliegas tus tropas", "done": deployment_ok, "active": cal_done and not deployment_ok,
         "help": "Despliega tus tropas una vez y pulsa F9 para terminar. Puedes guardar varios."},
    ]


VILLAGES = [("main", "Principal"), ("builder", "Nocturna"), ("both", "Las dos"), ("clan_games", "Juegos del Clan")]
UPGRADES = [
    ("none", "Solo atacar"),
    ("walls", "Mejorar muros"),
    ("cheapest", "Mejorar lo más barato"),
    ("expensive", "Mejorar lo más caro"),
    ("heroes", "Mejorar héroes"),
]


def village_label(village: str) -> str:
    return dict(VILLAGES).get(village, VILLAGES[0][1])


def village_from_label(label: str) -> str | None:
    return next((key for key, value in VILLAGES if value == label), None)


def upgrade_label(upgrade: str) -> str:
    return dict(UPGRADES).get(upgrade, UPGRADES[0][1])


def upgrade_from_label(label: str) -> str | None:
    return next((key for key, value in UPGRADES if value == label), None)


VILLAGE_HELP = {
    "main": "Ataca y mejora en la aldea principal.",
    "builder": "Solo farmea la aldea nocturna. Puede mejorar sus muros.",
    "both": "Aldea principal y, cuando no queda nada que hacer, farmea la nocturna hasta llenar su oro. "
            "Con muros, también mejora los de la nocturna.",
    "clan_games": "Juegos del Clan: acepta el desafío más fácil (botín primero), ataca hasta completarlo y coge "
                  "otro, hasta la puntuación máxima. No mejora nada ni desecha desafíos.",
}

UPGRADE_HELP = {
    "none": "Solo ataca; no mejora entre ataques.",
    "walls": "Ataca hasta llenar oro o elixir, mejora muros con los dos y vuelve a atacar. "
             "Mientras no hay constructor libre, farmea en la aldea pequeña.",
    "cheapest": "Ataca hasta llenar un depósito y mejora lo más barato; si no queda, mejora cualquier cosa. "
                "Si no puede iniciar nada, vuelve a comprobarlo cada 5 minutos.",
    "expensive": "Ataca hasta llenar un depósito y mejora lo más caro que pueda pagar, primero en constructores y "
                 "luego en investigación; si no queda, mejora cualquier cosa. Si no puede iniciar nada, "
                 "vuelve a comprobarlo cada 5 minutos.",
    "heroes": "Ataca hasta llenar un depósito y mejora héroes; si no quedan, mejora cualquier cosa. "
              "Si no puede iniciar nada, vuelve a comprobarlo cada 5 minutos.",
}


def village_help(village: str) -> str:
    return VILLAGE_HELP.get(village, VILLAGE_HELP["main"])


# The night village only knows how to upgrade walls (and, with them, one cheap building per spare builder).
NIGHT_UPGRADE_HELP = {
    "none": "Solo ataca hasta llenar el oro de la aldea nocturna y para.",
    "walls": "Ataca y, con oro o elixir lleno, mejora muros en lotes. Con más de un constructor libre pone la "
             "mejora más barata.",
}


def upgrades_for(village: str) -> list[tuple[str, str]]:
    """The 'between attacks' choices that mean something in `village`."""
    if village == "clan_games":
        return UPGRADES[:1]
    return [(k, v) for k, v in UPGRADES if village != "builder" or k in NIGHT_UPGRADE_HELP]


def upgrade_to_save(village: str, picked: str, saved: str) -> str:
    """What to store when a window sends `picked`. A saved choice the village does not offer is shown as 'none':
    that echo must not erase it, or visiting the night village would forget the main village's choice."""
    if picked == "none" and saved not in dict(upgrades_for(village)):
        return saved
    return picked


def upgrade_help(upgrade: str, village: str = "main") -> str:
    texts = NIGHT_UPGRADE_HELP if village == "builder" else UPGRADE_HELP
    return texts.get(upgrade, texts["none"])


_LOG_BAD = ("Error", "No se pudo", "Atencion", "Tiempo agotado", "Durante la recuperacion")
_LOG_WARN = ("Siguiente", "Sigo esperando", "Rindiendose", "Aviso de recarga", "Deposito lleno",
             "Cancelo una busqueda")
_LOG_OK = ("Atacando", "Hash correcto", "Mejora lanzada")


def log_level(line: str) -> str:
    """Colour of a log line: "ok", "warn", "bad" or "" (plain). The start of a recovery wins over the rest: its
    line begins with the reason, which can be any other message."""
    if "Intento recuperar" in line or line.startswith(_LOG_BAD):
        return "bad"
    if line.startswith(_LOG_WARN):
        return "warn"
    if line.startswith(_LOG_OK) or (line.startswith("Ataque ") and line.endswith(" completado")):
        return "ok"
    return ""
