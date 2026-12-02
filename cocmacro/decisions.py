"""Pure decisions: attack this village? surrender now?"""
from cocmacro.config import Config


def should_attack(gold: int | None, elixir: int | None, cfg: Config) -> bool:
    if gold is None or elixir is None:
        return False
    return gold > cfg.gold_min and elixir > cfg.elixir_min


def valid_damage(pct: int | None) -> int | None:
    """A damage reading that can be real. Above 100 is a misread (seen as '700%'): same as unreadable."""
    return pct if pct is not None and pct <= 100 else None


def should_surrender(pct: int | None, cfg: Config, time_left: int | None = None) -> bool:
    """Surrender when damage is above the % threshold OR the battle clock is below the time threshold."""
    pct = valid_damage(pct)
    by_pct = pct is not None and pct > cfg.surrender_pct
    by_time = cfg.surrender_time_s > 0 and time_left is not None and time_left < cfg.surrender_time_s
    return by_pct or by_time
