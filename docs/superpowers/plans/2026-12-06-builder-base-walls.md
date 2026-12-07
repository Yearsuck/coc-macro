# Builder Base walls

Goal: with `upgrade="walls"`, spend the Builder Base (night village) gold and elixir on walls, with the same method
as the main village. Requested and tested live on 2026-12-06 (maintainer away, autonomous run).

## What the game does (verified live, 1296x729, Spanish)

- The Construir popup of the Builder Base has `Recurso` (gold, elixir), `Tipo` (army, defence, hero, resource, new,
  permanent) and `Orden`. Any `Tipo` hides the walls. No type + `Coste min.` puts the `Muro x N` rows at the top.
  A resource press, or a press right after another one, is sometimes ignored or closes the popup: the filters are read
  by colour (selected = yellow) and set one press at a time.
- Tapping a `Muro` row selects a wall of that level and moves the camera to it. The bar then has 4 buttons
  (gold price only) or 5 (gold and elixir price, from level 9: both 1 000 000).
- `Mejorar mas` + `Anadir muro` only adds walls next to the selected one; with none, the press falls through to the
  village and the selection is lost. The batch works when the press lands on the bar: `+10`/`+1` add adjacent walls (x27 seen), `-1` takes them off, and the `Mejorar muros` dialog confirms (22 walls, 3 300 000 gold, one builder-free action). A lone wall is upgraded alone through its own window.
- A single wall opens `Mejorar al nivel N?` with a green cost button (coin or drop on it), no dialog of the batch kind.
- The free-builder counter is `free/total` in the same place as the main village's and `vision.free_count` reads it.

## Design

`cocmacro/bb_walls.py` (`upgrade_walls`), called from `builder_base.farm` before the attacks and before the cart
when `cfg.upgrade == "walls"`. The night village (`village="builder"`) waits for a builder when its gold is full
instead of stopping (every 5 minutes, until F8, also when nothing is payable). The hook runs in every
walls-mode visit to the Builder Base, also the ones the main village's walls mode makes while it waits for a builder.

## Not verified

- Elixir batches (only elixir singles seen: walls pay elixir from level 9, 1 000 000 each).
- A wall level whose bar has no price tag we know (a third resource, a rewards item button).
- Releases: nothing released.
