# Automatic deployment (approved 2026-12-04)

Goal: attack with whatever army is loaded, without recording a deployment again.

## Verified (2026-12-04, live)

`WM_KEYDOWN` / `WM_KEYUP` posted after `winctl.activate_instance` reaches the game while it is not in the
foreground: switching between `1` and `2` changed the bottom bar (4-7 % of its pixels), pressing the same key
again did not (1 % or less). Tested with one game window only.

## From the maintainer

Shortcuts shown on the cards, both villages: troops from `1`, heroes from `q`, spells from `a`, siege from `z`.
How many exist in each group depends on the army.

## Design

1. `winctl.post_key(win, key)`, inside the input lock like a click.
2. `armybar.py` (pure, frame in, data out): the cards in the bar, each with its key label and whether it still has
   units (coloured) or is spent (grey). The key is read from the card, never assumed.
3. `autodeploy.py`, against a small protocol like `upgrades.Screen`:
   - zoom out (as today);
   - order: siege, troops left to right, heroes;
   - troops: press the key, tap points along the edge until the card is spent; a point that does not take (red
     zone) is skipped;
   - siege and heroes: press once, tap once, never press again (a second press fires the hero ability);
   - spells: not cast in this version;
   - stop at once on F8 and when the battle ends.
4. A new choice "Automatico" next to the recordings. Recordings keep working and stay the default.

## Steps

1. Capture troop bars from real battles (main village, small and large window, bar with few and many cards, bar
   that needs scrolling). Frames stay local; fixtures are masked to the bar before committing.
2. `armybar.py` with tests on those fixtures.
3. `winctl.post_key` and a two-window check that the key reaches the right instance.
4. `autodeploy.py` with a fake screen in tests.
5. Wire it into both UIs.
6. Supervised live attacks: count units left in the bar after each one.

## Open

- Long army: the maintainer believes the keys also work for cards out of view (not verified). Check it live; if
  true, the bar only has to be scrolled to read the cards, not to use them.
- Where heroes should go: same edge as the troops, or spread.
- The Builder Base has its own card handling (`builder_base.py`); move it to this module only after the main
  village works.

## Changed while building (agreed with the maintainer on 2026-12-04)

- Order: troops, siege, heroes; then the spells are cast from the drop ring towards the centre.
- Drops go all round the village, just outside the red zone line when it is seen.
- Later the maintainer asked for it to be preferred: new accounts default to it; recordings stay selectable.
