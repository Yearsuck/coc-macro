# Farming and upgrade modes (draft, not approved)

## Two choices instead of today's mode list

- Village: main, Builder Base, or both.
- Between attacks: nothing, walls, cheapest upgrade, most expensive upgrade, heroes.

## Cycle of every upgrading mode

1. Attack until the storages are full.
2. Upgrade what the mode asks for. If nothing of that kind is left, upgrade anything else.
3. Go back to 1.
4. Storages full and nothing can be started: check for a free builder every few minutes.

## Rules agreed with the maintainer

- "Most expensive" means the most expensive upgrade the storage capacity allows: keep farming until it can be
  paid, instead of buying whatever is affordable now.
- The Builder Base is farmed and upgraded too.
- "Both villages": fill one, then the other (faster than alternating).
- Deployment: the automatic one is preferred; recording and replaying stays available.

## Steps

1. Split `mode` into `village` and `upgrade` in the config, mapping today's values.
2. Most expensive: read the Construir list sorted by cost and the storage capacity; farm until it is affordable.
3. Heroes only, with the fallback to anything else.
4. Builder Base upgrades (its own builder menu; nothing of it is read today).
5. Both villages in sequence.
6. Both interfaces.

## Open

- Gems must never be spent, in either village: the Builder Base upgrade windows have to be learnt first.
