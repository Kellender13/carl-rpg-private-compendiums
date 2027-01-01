# Carl-RPG Private Compendiums

Standalone Foundry VTT module for the `carl-rpg` system. It contains converted mobs and embedded attacks, gear and consumables, skills and spells, classes and races, achievements, and loot boxes sourced from the DCC compendium project.

## Install

Install this module in a Foundry world running the Carl-RPG system. Enable **Carl-RPG Private Compendiums** in the world's Manage Modules screen. The module's packs are available in the Compendium sidebar.

## Achievement badges

Achievement entries use the tier artwork already shipped with Carl-RPG: Bronze, Silver, Gold, Platinum, Legendary, and Celestial. Their image paths point to `systems/carl-rpg/assets/achievements/` so the badges stay consistent with the system's own achievement UI.

## Remove an awarded achievement

On a crawler's character sheet, a GM can use the trash button on an achievement row. The module asks for confirmation and deletes only that awarded achievement Item embedded on the crawler. It does not change the compendium definition. This action is GM-only.

## Content conversion notes

- Mobs are Carl-RPG `mob` Actors. Their attack rows are embedded Carl-RPG `mobAttack` Items.
- Loot boxes are Carl-RPG `lootBox` Actors, not generic Items.
- Gear, weapons, armor, potions, scrolls, and supplies use Carl-RPG's `item` sheet. Skills, spells, classes, races, and achievements use their dedicated item types.
- Original DCC system data and provenance are retained under `flags.carl-rpg-private-compendiums.sourceSystem` (and source flags) where there is no direct Carl-RPG field equivalent. Descriptions and images are retained, and DCC module asset paths are rewritten to this module.
- This conversion preserves source text and records, but some DCC-only automation does not have a one-to-one Carl-RPG mechanic. Review those entries in Foundry before play.

## Build

Run `python scripts/build-module.py` from this folder to regenerate the six legacy-compatible compendium files from the DCC v1.6.5 source folder beside this module. The generator intentionally points achievements to the Carl-RPG system's own tier badge assets.

