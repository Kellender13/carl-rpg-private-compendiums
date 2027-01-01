#!/usr/bin/env python3
"""Split mixed equipment packs, activate supported bonuses, and add four original neighborhoods.

Run from this module directory: python scripts/reorganize-and-build-neighborhoods.py
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKS = ROOT / "packs"
DOCS = ROOT / "docs"
DOCS.mkdir(exist_ok=True)


def read_pack(filename: str) -> list[dict]:
    path = PACKS / filename
    return [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]


def write_pack(filename: str, documents: list[dict]) -> None:
    path = PACKS / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(d, ensure_ascii=False, separators=(",", ":")) for d in documents) + "\n", encoding="utf-8")


def plain(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", text or ""))).strip()


def change_id(doc_id: str, target_type: str, target: str, value: str) -> str:
    return hashlib.sha1(f"{doc_id}|{target_type}|{target}|{value}".encode()).hexdigest()[:16]


def change(doc: dict, target_type: str, target: str, value: str, *, mode: str = "add", label: str = "") -> dict:
    result = {"id": change_id(doc["_id"], target_type, target, value), "label": label or doc["name"],
              "targetType": target_type, "target": target, "mode": mode, "value": value,
              "capMax": "", "levelGate": 0, "damageDiceKind": "", "damageType": "", "conditions": []}
    return result


STAT = {
    "strength": "str", "str": "str", "dexterity": "dex", "dex": "dex",
    "constitution": "con", "con": "con", "intelligence": "int", "int": "int",
    "charisma": "cha", "cha": "cha",
}
DMG_TYPES = {"acid": "acid", "bludgeoning": "bludgeoning", "electric": "electric", "fire": "fire",
             "force": "force", "holy": "holy", "ice": "ice", "necrotic": "necrotic",
             "piercing": "piercing", "poison": "poison", "psychic": "psychic", "slashing": "slashing", "sonic": "sonic"}


def supported_changes(doc: dict, skill_names: list[str], attack_skill_names: list[str]) -> list[dict]:
    """Translate explicit numeric and resistance grants into Carl-RPG ChangeEntry rows."""
    text = plain(doc.get("system", {}).get("description", ""))
    low = text.casefold()
    found: list[dict] = []
    used: set[tuple[str, str, str]] = set()
    contextual = bool(re.search(r"\bsituational\b", text, re.I))

    def add(tt: str, target: str, val: str, mode: str = "add", label: str = "", condition: str = "") -> None:
        key = (tt, target.casefold(), val)
        if key not in used:
            used.add(key)
            row = change(doc, tt, target, val, mode=mode, label=label)
            if contextual or condition:
                trigger = next((sentence.strip() for sentence in re.split(r"(?<=[.!?])\s+", text) if "situational" in sentence.casefold()), "GM confirms the described situation")
                row["conditions"] = [{"id": change_id(doc["_id"], "condition", target, val), "label": (condition or trigger)[:180], "default": False}]
            found.append(row)

    # Stat grants, including percentages written as a percentage of the current base stat.
    all_stats = re.finditer(r"([+-]?\d+)\s*(?:to\s+)?all\s+stats\b", text, re.I)
    for m in all_stats:
        for target in STAT.values():
            add("stat", target, m.group(1), label="All-stat bonus")
    stat_pat = re.compile(r"([+-]?\d+)\s*(?:to\s+)?(strength|str|dexterity|dex|constitution|con|intelligence|int|charisma|cha)\s*(?:stat)?\b", re.I)
    for m in stat_pat.finditer(text):
        add("stat", STAT[m.group(2).casefold()], m.group(1))
    pct_pat = re.compile(r"([+-]?\d+)\s*%\s*(?:to\s+)?(strength|str|dexterity|dex|constitution|con|intelligence|int|charisma|cha)(?:\s+stat)?\b", re.I)
    for m in pct_pat.finditer(text):
        target, pct = STAT[m.group(2).casefold()], int(m.group(1)) / 100
        add("stat", target, f"@stats.{target}.value * {pct:g}", label=f"{m.group(1)}% {m.group(2)}")
    if re.search(r"\+\s*2\s+(?:buff\s+)?to\s+charisma\b", text, re.I):
        add("stat", "cha", "2")

    # Numeric Damage Resistance is the system's resource target `dr`.
    for m in re.finditer(r"([+-]?\d+)\s*(?:damage\s+resistance|\bDR\b)", text, re.I):
        add("resource", "dr", m.group(1))
    for m in re.finditer(r"([+-]?\d+)\s*(?:to\s+)?evade\b", text, re.I):
        add("rollMode", "evadeBonus", m.group(1))
    for m in re.finditer(r"([+-]?\d+)\s*(?:to\s+)?(?:maximum\s+)?(?:health\s+bar\s+slots?|HB\s+slots?)", text, re.I):
        add("resource", "hb.max", m.group(1))
    for m in re.finditer(r"([+-]?\d+)\s*(?:to\s+)?(?:maximum\s+)?mana(?:\s+slots?)?", text, re.I):
        add("resource", "mana.max", m.group(1))

    # Exact system skill names prevent phrases like "+2 to a door" being turned into fake bonuses.
    for skill in sorted(skill_names, key=len, reverse=True):
        escaped = re.escape(skill)
        for m in re.finditer(rf"([+-]?\d+)\s*(?:to\s+)?(?:the\s+|its\s+next\s+|their\s+next\s+|the\s+next\s+)?{escaped}(?:\s+(?:skill\s+)?(?:ranks?|checks?))?\b", text, re.I):
            add("skillRank", skill, m.group(1))
        for m in re.finditer(rf"(?:gain|learn|receive)\s+{escaped}\s+skill\s+at\s+rank\s+(\d+)", text, re.I):
            add("skillRank", skill, m.group(1), mode="upgrade", label=f"Grant {skill} at Rank {m.group(1)}")

    if re.search(r"\b(?:charisma-related|charisma related)\s+checks\b", text, re.I):
        m = re.search(r"\+(\d+)\s+to\s+(?:any\s+)?charisma-related\s+checks", text, re.I)
        if m:
            add("stat", "cha", m.group(1))
    if re.search(r"\+\s*\d+\s+to\s+ranged\s+combat", text, re.I):
        m = re.search(r"\+\s*(\d+)\s+to\s+ranged\s+combat", text, re.I)
        if m:
            ranged = [n for n in skill_names if n.casefold() in {"bow", "crossbow", "handgun", "shotgun", "shuriken", "slingshot", "javelin"}]
            for target in ranged:
                add("skillRank", target, m.group(1), label="Ranged-combat bonus")

    damage_buff = re.search(r"\+\s*(\d+)\s+damage\s+buff\s+against\s+boss(?:es)?", text, re.I)
    if damage_buff:
        for target in attack_skill_names:
            row = change(doc, "skillDamage", target, damage_buff.group(1), label=f"{doc['name']} vs. bosses")
            row["damageDiceKind"] = "flat"
            row["conditions"] = [{"id": change_id(doc["_id"], "boss-condition", target, damage_buff.group(1)), "label": "Target is a Boss", "default": False}]
            found.append(row)
    larger = re.search(r"\+\s*(\d+)\s+damage\s+to\s+creatures\s+larger\s+than\s+the\s+crawler", text, re.I)
    if larger:
        for target in attack_skill_names:
            row = change(doc, "skillDamage", target, larger.group(1), label=f"{doc['name']} vs. larger targets")
            row["damageDiceKind"] = "flat"
            row["conditions"] = [{"id": change_id(doc["_id"], "size-condition", target, larger.group(1)), "label": "Target is larger than the crawler", "default": False}]
            found.append(row)
    if "blueglass slingcaster" in doc.get("name", "").casefold():
        add("skillRank", "Slingshot", "1", label="Firing from cover", condition="Firing from cover")
    special = doc.get("name", "").casefold()
    if special == "quiet-step overshoes":
        add("skillRank", "Stealth", "1", label="Quiet movement on hard floors", condition="Moving quietly on an ordinary hard floor")
    elif special == "floor five filter hood":
        add("skillRank", "Endurance", "2", label="Resist inhaled irritants", condition="Resisting a mundane inhaled irritant")
    elif special == "scroll: anchor pulse":
        add("stat", "str", "2", label="Resist forced movement", condition="Resisting forced movement")

    # Resistance and immunity against a named Carl-RPG damage type.
    for label, state in (("immune", "immune"), ("immunity", "immune"), ("resistant", "resist"), ("resistance", "resist")):
        for damage in DMG_TYPES:
            if re.search(rf"\b{label}\s+to\s+(?:{damage})(?:\s+damage)?\b|\b{label}\s+(?:{damage})(?:\s+damage)?\b", low):
                add("resistance", DMG_TYPES[damage], state, label=f"{state.title()} to {damage.title()}")

    paired_skill = doc.get("system", {}).get("weaponSkill", "")
    if paired_skill:
        for m in re.finditer(r"(?:adds?|deals?)\s*\+\s*(\d+)\s+damage|\+\s*(\d+)\s+damage\b", text, re.I):
            amount = next((group for group in m.groups() if group), None)
            if amount:
                add("skillDamage", paired_skill, amount, label=f"{doc['name']} damage bonus")
                found[-1]["damageDiceKind"] = "flat"

    return found


def classify(doc: dict) -> str:
    sys = doc.get("system", {})
    desc = plain(sys.get("description", "")).casefold()
    name = doc.get("name", "").casefold()
    ckind = (sys.get("consumable", {}).get("kind") or "").casefold()
    if ckind in {"potion", "scroll", "other"}:
        return {"potion": "consumables-potions", "scroll": "consumables-scrolls", "other": "consumables-other"}[ckind]
    if (re.match(r"^\+\d+\s+.+\s+enchanted\s+(?:accessory|clothing|armor|weapon|dagger|short sword|axe|mace|spear|bow)\b", name)
        or re.match(r"^(?:acid|electric|fire|ice|poison) resistant enchanted clothing$", name)
        or re.match(r"^once-per-floor recovery enchanted accessory$", name)
        or "generic enchanted" in name):
        return "generic-enchanted"
    source = doc.get("flags", {}).get("carl-rpg-private-compendiums", {}).get("sourceSystem", {})
    src_kind = str(source.get("sourceType", "")).casefold()
    weapon_words = r"\b(?:weapon|dagger|stiletto|sword|axe|hatchet|mace|club|spear|lance|bow|crossbow|slingshot|shotgun|handgun|warhammer|gauntlet|knife|rapier|polearm|javelin|shuriken)\b"
    is_weapon = src_kind in {"weapon", "weapons"} or bool(re.search(weapon_words, name + " " + desc))
    is_armor = bool(re.search(r"\b(?:armor|armour|shield|buckler|bracer|wristguard|knee guard|kneepad|greave|helmet|hockey pads)\b", name + " " + desc))
    wear = bool(sys.get("slots"))
    magic = bool(re.search(r"\b(?:enchanted|magical|magic|patch|artifact|cursed|divine|elemental)\b", name + " " + desc))
    if is_weapon:
        return "magical-weapons" if magic else "mundane-weapons"
    if is_armor:
        return "magical-armor" if magic else "mundane-armor"
    if magic:
        return "magical-gear"
    if wear:
        return "mundane-gear"
    return "mundane-gear"


def safe_item_id(prefix: str, name: str) -> str:
    return hashlib.sha1(f"{prefix}|{name}".encode()).hexdigest()[:16]


def make_item(template: dict, name: str, description: str, tier: str, *, slots: list[str] | None = None,
              changes: list[dict] | None = None, weapon_skill: str = "", quantity: int = 1,
              consumable_kind: str = "") -> dict:
    item = json.loads(json.dumps(template))
    slot_icon = {"accessory": "accessory.svg", "arms": "arms.svg", "feet": "feet.svg", "head": "head.svg", "legs": "legs.svg", "mainHand": "mainHand.svg", "offHand": "offHand.svg", "torso": "torso.svg", "tattoo": "tattoo.svg", "held": "mainHand.svg"}
    icon = f"systems/carl-rpg/assets/gear-slots/{slot_icon.get((slots or ['accessory'])[0], 'accessory.svg')}"
    item.update({"_id": safe_item_id("neighborhood-item", name), "name": name, "img": icon,
                 "folder": None, "sort": 0, "effects": [], "ownership": {"default": 0}})
    s = item["system"]
    s.update({"description": description, "changes": changes or [], "quantity": quantity, "equipped": False,
              "weaponSkill": weapon_skill, "slots": slots or [], "twoHanded": False, "consumable": json.loads(json.dumps(s.get("consumable", {})))})
    if consumable_kind:
        s["consumable"]["kind"] = consumable_kind
    flags = item.setdefault("flags", {}).setdefault("dcc-source", {}).setdefault("dcc-private-compendiums", {})
    flags.update({"lootTier": tier, "lootTierReason": "neighborhood reward tier", "lootDistributionEligible": True})
    item["flags"].setdefault("carl-rpg-private-compendiums", {})["neighborhood"] = True
    return item


NEIGHBORHOODS = [
    {
        "floor": 1, "name": "Sump-Side Switchyard", "mood": "A cargo terminal built over a churning black sump. Brass lamps blink in patterns that no timetable admits to using.",
        "hook": "A freight lift will carry the party to a safer block, but its route key is stuck inside a nest of trackside scavengers.",
        "locations": ["The dead-letter platform, where every lost parcel whispers its last address.", "The chainwheel house, a cramped control room above the sump.", "Platform Nine-and-a-Half-Shift, a half-built spur that appears only during a power dip."],
        "hazard": "Every third round, a warning bell rings. A crawler on the rails must pass a DC 12 Dexterity check or take 1d4 bludgeoning damage and be moved 10 feet.",
        "mobs": [
            ("Ticket-Ripper Skitter", 1, "Small scavenger mob; paper-thin plates and hooked forelimbs", "Hooking bite", "1d4+1", "piercing", "10 feet"),
            ("Sump-Lantern Leech", 2, "A lamprey-like glow hunter that clings to warm machinery", "Siphon snap", "1d6+2", "acid", "5 feet"),
            ("Switchback Bailiff", 3, "A rail-yard enforcer in a dented signal helmet", "Signal-pole sweep", "1d8+2", "bludgeoning", "5 feet"),
        ],
        "treasure": [
            ("Switchyard Ratchet", "A compact tool for jammed latches and bent rails. +2 to Repair checks while held.", ["held"], [("skillRank", "Repair", "2")]),
            ("Signalman's Sump Coat", "A stitched waterproof coat. While worn, gain +1 Damage Resistance.", ["torso"], [("resource", "dr", "1")]),
            ("Dead-Letter Token", "A brass token that grows warm near a concealed door. Gain +1 to Investigation checks.", ["accessory"], [("skillRank", "Investigation", "1")]),
        ],
    },
    {
        "floor": 1, "name": "The Lantern Mile", "mood": "A narrow shopping lane of fogged glass, shuttered kiosks, and lamps that burn with captive sunset.",
        "hook": "A street vendor has gone silent. Their lantern inventory still sells itself, but each purchase attracts something from the fog.",
        "locations": ["The Wick Exchange, where flame is traded by the minute.", "The Mirror Arcade, a row of booths that show shoppers arriving from the wrong direction.", "The Last Open Kiosk, stocked with maps whose streets rearrange when folded."],
        "hazard": "The fog swallows sight beyond 30 feet. A bright light reveals hidden tracks but also draws one extra Bottleglass Swarm after 1d4 rounds.",
        "mobs": [
            ("Wick-Cap Wisp", 1, "A soot sprite with a candle-snuffer cap and a greedy blue flame", "Hot wax flick", "1d4+1", "fire", "15 feet"),
            ("Bottleglass Swarm", 2, "A flock of tiny glass-winged scavengers that move as one", "Shatter rush", "1d6+2", "slashing", "10 feet"),
            ("Bell-Hanger Broker", 3, "A lanky toll collector draped in bells and counterfeit tags", "Clapper maul", "1d8+2", "bludgeoning", "5 feet"),
        ],
        "treasure": [
            ("Lantern-Mile Wickglass", "A hooded lamp with a steady amber glow. Gain +1 to Perception checks while investigating dim or smoky areas.", ["held"], [("skillRank", "Perception", "1")]),
            ("Patch of the Lit Way", "A tiny stitched streetlamp. While attached, gain +2 to Survival checks and +1 Charisma.", ["accessory"], [("skillRank", "Survival", "2"), ("stat", "cha", "1")]),
            ("Fog-Cutter Shawl", "A silver-thread shawl. Gain +1 Evade while worn.", ["torso"], [("rollMode", "evadeBonus", "1")]),
        ],
    },
    {
        "floor": 2, "name": "The Flooded Foundry", "mood": "A machine district drowned to its rafters. Every valve is labeled; none agree on which way is open.",
        "hook": "A neighborhood pump has stopped. Restarting it reveals a dry stairwell, but the pressure chamber has begun to sing.",
        "locations": ["The Rivet Chapel, where old workers' tags hang from a copper pipe organ.", "The Pressure Garden, a thicket of hoses that breathe in and out.", "The Sunken Tool Crib, visible through a porthole beneath six feet of water."],
        "hazard": "At initiative 20, water surges through one marked lane. Crawlers there make a DC 14 Strength check or are pushed 15 feet and lose their next interaction.",
        "mobs": [
            ("Sluiceback Eel", 4, "A broad, plated eel that swims through flooded corridors", "Valve-jaw bite", "1d8+2", "piercing", "5 feet"),
            ("Boiler-Crab Porter", 5, "A squat iron-shelled crab with a furnace vent on its back", "Steam-claw", "1d8+3", "fire", "5 feet"),
            ("Pressure Choir", 6, "Three waterlogged masks that speak in one crushing note", "Resonant burst", "2d6+2", "sonic", "30 feet"),
        ],
        "treasure": [
            ("Sluice Diver's Boots", "Weighted boots with a one-way drain. Gain +2 to Endurance checks against cold or immersion.", ["feet"], [("skillRank", "Endurance", "2")]),
            ("Boilerplate Sump Shield", "A riveted slab that locks against the forearm. Gain +2 Damage Resistance while held.", ["held"], [("resource", "dr", "2")]),
            ("Reclaimer's Brine Battery", "A sealed charge canister for salvage work. Gain +2 to Salvage checks while carried.", ["accessory"], [("skillRank", "Salvage", "2")]),
        ],
    },
    {
        "floor": 2, "name": "Velvet Static", "mood": "An entertainment block where every screen plays a different crawler's memory, badly dubbed and a little too loud.",
        "hook": "A trapped broadcaster is repeating a warning from tomorrow. Their studio can expose the exit route if the party shuts down the feedback tower.",
        "locations": ["The Quiet Booths, soundproof rooms that leak laughter under the door.", "The Feedback Tower, a bent aerial cage above the rooftops.", "The Velvet Queue, a red-carpet line of mannequins waiting for a show that never starts."],
        "hazard": "When a screen flashes, each crawler who can see it makes a DC 13 Wisdom check. On a failure, they lose their reaction until the start of their next turn.",
        "mobs": [
            ("Static Mummer", 4, "A stagehand whose face flickers between borrowed expressions", "Cable-lash", "1d8+2", "electric", "10 feet"),
            ("Antenna Maw", 5, "A ceiling crawler with a dish-shaped jaw that drinks nearby signals", "Signal bite", "1d8+3", "psychic", "5 feet"),
            ("Laughtrack Double", 6, "A fast, faceless copy that repeats the last gesture it witnessed", "Cue-card slash", "2d6+2", "slashing", "5 feet"),
        ],
        "treasure": [
            ("Quiet-Channel Visor", "A matte visor that dims hostile screens. Gain +2 to Stealth checks while navigating active displays.", ["head"], [("skillRank", "Stealth", "2")]),
            ("Feedback Pin", "A tiny enamel pin that dampens heckling. Gain +1 Charisma and +1 to Performance checks.", ["accessory"], [("stat", "cha", "1"), ("skillRank", "Performance", "1")]),
            ("Static Scrubber Dose", "A bitter spray clears one minor electronic or sensory interference effect at GM discretion.", [], [], "potion"),
        ],
    },
]


def add_neighborhood_content(items: list[dict], mobs: list[dict], skill_names: list[str]) -> tuple[list[dict], list[dict], list[dict]]:
    template = next(i for i in items if i.get("type") == "item")
    new_items: list[dict] = []
    new_mobs: list[dict] = []
    journals: list[dict] = []
    floor_damage = {1: (1, 5), 2: (4, 10)}
    for hood in NEIGHBORHOODS:
        for mobname, level, detail, attack_name, damage, dtype, rng in hood["mobs"]:
            base = next(m for m in mobs if m.get("type") == "mob")
            actor = json.loads(json.dumps(base))
            actor.update({"_id": safe_item_id("hood-mob", mobname), "name": mobname,
                          "img": "icons/creatures/abilities/mouth-teeth-rows-red.webp", "folder": None, "sort": 0,
                          "effects": [], "items": [], "ownership": {"default": 0}})
            actor["system"].update({"level": level, "creatureType": f"Neighborhood {hood['floor']}", "mobTier": "standard",
                                    "move": "20", "isElite": False, "actionsPerRound": 1, "attacks": [], "conditions": [],
                                    "aiText": f"<p><strong>Neighborhood:</strong> {hood['name']} (Floor {hood['floor']}).</p><p>{detail}. It fights to protect its territory and breaks off once reduced below one-quarter Health unless cornered.</p>"})
            stats = actor["system"].get("stats", {})
            values = {"str": min(20, 3 + level), "dex": min(20, 5 + level), "con": min(20, 4 + level), "int": 2 if level < 6 else 3, "cha": 2}
            actor["system"]["stats"] = {k: {"value": v, "bonus": 0, "effective": v, "mod": 0, "label": stats.get(k, {}).get("label", "")} for k, v in values.items()}
            actor["items"] = [{"_id": safe_item_id(mobname, attack_name), "name": attack_name, "type": "mobAttack", "img": "icons/svg/sword.svg",
                               "system": {"description": f"{detail}.", "toHit": str(9 + level), "damage": damage, "damageType": dtype,
                                          "range": rng, "cooldown": "", "isArea": False, "splash": False, "areaOverride": "",
                                          "armorPiercing": False, "evadeMode": "", "targetEffects": [], "skill": "", "stat": "dex"},
                               "effects": [], "flags": {"carl-rpg-private-compendiums": {"neighborhood": hood["name"]}}}]
            actor["flags"].setdefault("carl-rpg-private-compendiums", {})["neighborhood"] = hood["name"]
            new_mobs.append(actor)

        tier = "bronze" if hood["floor"] == 1 else "silver"
        for thing in hood["treasure"]:
            name, description, slots, raw_changes = thing[:4]
            consumable = thing[4] if len(thing) > 4 else ""
            item = make_item(template, name, f"<p>{description}</p>", tier, slots=slots, consumable_kind=consumable)
            item["system"]["changes"] = [change(item, tt, target, value) for tt, target, value in raw_changes]
            new_items.append(item)
        page_blocks = [f"<h2>Floor {hood['floor']}: {hood['name']}</h2><p>{hood['mood']}</p>",
                       f"<h3>Hook</h3><p>{hood['hook']}</p>", "<h3>Key locations</h3><ul>" + "".join(f"<li>{x}</li>" for x in hood["locations"]) + "</ul>",
                       f"<h3>Neighborhood hazard</h3><p>{hood['hazard']}</p>",
                       "<h3>Encounter roster</h3><ul>" + "".join(f"<li><strong>{m[0]}</strong> (Level {m[1]}): {m[2]}; attack: {m[3]} ({m[4]} {m[5]}, {m[6]}).</li>" for m in hood["mobs"]) + "</ul>",
                       "<h3>Treasure</h3><ul>" + "".join(f"<li><strong>{t[0]}</strong>: {t[1]}</li>" for t in hood["treasure"]) + "</ul>"]
        journals.append({"_id": safe_item_id("neighborhood-journal", hood["name"]), "name": hood["name"], "pages": [{"_id": safe_item_id(hood["name"], "page"), "name": hood["name"], "type": "text", "text": {"content": "".join(page_blocks), "format": 1}, "sort": 0}], "folder": None, "sort": 0, "ownership": {"default": 0}, "flags": {"carl-rpg-private-compendiums": {"floor": hood["floor"], "source": "Original homebrew neighborhood"}}})
    return new_items, new_mobs, journals


def make_pdf() -> Path:
    out = DOCS / "Floor-1-2-Neighborhoods.pdf"
    escape = html.escape
    sections = []
    for h in NEIGHBORHOODS:
        rows = "".join(f"<tr><td><b>{escape(m[0])}</b></td><td>Level {m[1]}<br>{escape(m[2])}</td><td>{escape(m[3])}<br>{escape(m[4])} {escape(m[5])} / {escape(m[6])}</td></tr>" for m in h["mobs"])
        treasures = "".join(f"<li><b>{escape(t[0])}.</b> {escape(t[1])}</li>" for t in h["treasure"])
        locations = "".join(f"<li>{escape(x)}</li>" for x in h["locations"])
        sections.append(f"<section><div class='kicker'>FLOOR {h['floor']}</div><h1>{escape(h['name'])}</h1><p class='mood'>{escape(h['mood'])}</p><h2>Neighborhood Hook</h2><p>{escape(h['hook'])}</p><h2>Key Locations</h2><ul>{locations}</ul><h2>District Hazard</h2><p class='callout'>{escape(h['hazard'])}</p><h2>Encounter Roster</h2><table><thead><tr><th>Mob</th><th>Level / Profile</th><th>Signature Attack</th></tr></thead><tbody>{rows}</tbody></table><h2>Treasure</h2><ul>{treasures}</ul><h2>GM Notes</h2><p>Use the district hazard to change the shape of a fight, not to punish a failed roll. The listed treasure can be granted directly or placed in a neighborhood loot box. Floor 1 items are bronze tier; Floor 2 items are silver tier.</p></section>")
    document = """<!doctype html><html><head><meta charset='utf-8'><style>
      @page{size:letter;margin:.62in .68in .7in;@bottom-left{content:'Beyond the Gates · Carl-RPG Homebrew';font:8pt Arial;color:#5a6270}@bottom-right{content:counter(page);font:8pt Arial;color:#5a6270}}
      *{box-sizing:border-box}body{font:9.5pt/1.38 Arial,sans-serif;color:#252b33;margin:0}h1{font-size:24pt;line-height:1.12;color:#8d1c2e;margin:4px 0 8px}h2{font-size:12pt;color:#315d74;margin:10px 0 4px;border-bottom:1px solid #d6d0c4;padding-bottom:3px}p{margin:4px 0 6px}ul{padding-left:18px;margin:3px 0 6px}li{margin:2px 0}.cover{height:9.1in;display:flex;flex-direction:column;justify-content:center;text-align:center;background:#152435;color:#f1eee7;padding:1.1in}.cover h1{font-size:34pt;color:#f0bd50;letter-spacing:1px}.cover .deck{font-size:14pt;color:#e7e2d7}.cover .note{font-size:10pt;margin-top:26px}.kicker{font-weight:bold;letter-spacing:2px;color:#b27a25;margin-bottom:4px}.mood{font-size:11pt;color:#536575}.callout{border-left:4px solid #b27a25;background:#f4efe4;padding:7px 10px}table{width:100%;border-collapse:collapse;font-size:8.5pt;margin:4px 0 6px}th{background:#263d50;color:white;text-align:left;padding:5px}td{border:1px solid #c8c2b8;background:#fbfaf7;vertical-align:top;padding:5px}tr{break-inside:avoid}section{page-break-before:always}.source-note{font-size:8.5pt;color:#616976}
      </style></head><body><div class='cover'><h1>NEIGHBORHOODS<br>BEYOND THE GATES</h1><p class='deck'>Four original districts for Floors 1 and 2<br>A Carl-RPG homebrew supplement</p><p class='note'>Hooks, keyed locations, hazards, 12 original mobs, and tiered treasure with active Carl-RPG item effects.</p><p class='source-note'>All locations, creatures, and treasure in this supplement are original homebrew content.</p></div>""" + "".join(sections) + "</body></html>"
    html_path = DOCS / "Floor-1-2-Neighborhoods.html"
    html_path.write_text(document, encoding="utf-8")
    edge_candidates = [Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"), Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")]
    edge = next((p for p in edge_candidates if p.exists()), None)
    if edge is None:
        raise RuntimeError("Chromium/Edge is required to print the neighborhood PDF.")
    profile = Path(tempfile.mkdtemp(prefix="carl-rpg-pdf-"))
    subprocess.run([str(edge), "--headless=new", "--disable-gpu", "--no-sandbox", "--no-pdf-header-footer", f"--user-data-dir={profile}", f"--print-to-pdf={out}", html_path.as_uri()], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    html_path.unlink(missing_ok=True)
    return out


def main() -> None:
    legacy_items = PACKS / "gear-consumables.db"
    if legacy_items.exists():
        gear = read_pack("gear-consumables.db")
    else:
        gear = []
        seen = set()
        for key in ("mundane-gear", "mundane-weapons", "mundane-armor", "magical-gear", "magical-weapons", "magical-armor", "generic-enchanted", "consumables-potions", "consumables-scrolls", "consumables-other"):
            for doc in read_pack(f"{key}.db"):
                if doc.get("flags", {}).get("carl-rpg-private-compendiums", {}).get("neighborhood"):
                    continue
                if doc["_id"] not in seen:
                    seen.add(doc["_id"])
                    gear.append(doc)
    if (PACKS / "mobs.db").exists():
        mobs = read_pack("mobs.db")
    else:
        mobs = []
        keys = ["mobs-a-d", "mobs-e-h", "mobs-i-l", "mobs-m-p", "mobs-q-r", "mobs-s-t", "mobs-u-z"]
        if not (PACKS / "mobs-q-r.db").exists():
            keys[4:6] = ["mobs-q-t"]
        for key in keys:
            mobs.extend(read_pack(f"{key}.db"))
    skills = read_pack("skills-spells.db")
    skill_names = sorted({x["name"] for x in skills if x.get("type") == "skill"}, key=len, reverse=True)
    pack_map: dict[str, list[dict]] = {}
    active_count = 0
    category_counts: dict[str, int] = {}
    for doc in gear:
        key = classify(doc)
        if "weapons" in key:
            known_weapon_skills = ["Axe", "Bow", "Club", "Crossbow", "Dagger", "Handgun", "Javelin", "Lance", "Longsword", "Polearm", "Quarterstaff", "Rapier", "Shotgun", "Shuriken", "Slingshot", "Warhammer"]
            item_name = doc["name"].casefold()
            exact_skill = next((name for name in skill_names if name.casefold() == item_name), None)
            if exact_skill:
                doc["system"]["weaponSkill"] = exact_skill
            for weapon_skill in ([] if exact_skill else known_weapon_skills):
                if re.search(rf"\b{re.escape(weapon_skill.casefold())}\b", item_name):
                    doc["system"]["weaponSkill"] = weapon_skill
                    if "held" not in doc["system"].get("slots", []):
                        doc["system"].setdefault("slots", []).append("held")
                    break
        attack_skill_names = sorted({x["name"] for x in skills if x.get("type") == "skill" and x.get("system", {}).get("category") == "attack"})
        changes = supported_changes(doc, skill_names, attack_skill_names)
        is_consumable = (doc["system"].get("consumable", {}).get("kind") or "").casefold() in {"potion", "scroll", "other"}
        if is_consumable and changes:
            buff = doc["system"].setdefault("consumable", {}).setdefault("buff", {})
            buff["label"] = doc["name"]
            # A zero duration means GM ends the scene-long buff when that scene ends.
            if re.search(r"one scene|until the scene ends|scene-long", plain(doc["system"].get("description", "")), re.I):
                buff["duration"] = 0
            buff.setdefault("unit", "minutes")
            buff["changes"] = changes
            doc["system"]["changes"] = []
        else:
            doc["system"]["changes"] = changes
        if changes:
            active_count += len(changes)
        pack_map.setdefault(key, []).append(doc)
        category_counts[key] = category_counts.get(key, 0) + 1

    new_items, new_mobs, journals = add_neighborhood_content(gear, mobs, skill_names)
    for doc in new_items:
        key = classify(doc)
        pack_map.setdefault(key, []).append(doc)
        category_counts[key] = category_counts.get(key, 0) + 1
    mobs = list({d["_id"]: d for d in [*mobs, *new_mobs]}.values())
    ranges = [("mobs-a-d", "A-D"), ("mobs-e-h", "E-H"), ("mobs-i-l", "I-L"),
              ("mobs-m-p", "M-P"), ("mobs-q-r", "Q-R"), ("mobs-s-t", "S-T"), ("mobs-u-z", "U-Z")]
    for key, label in ranges:
        lo, hi = label.split("-")
        docs = [d for d in mobs if lo <= (d.get("name", "")[:1].upper() or "A") <= hi]
        write_pack(f"{key}.db", docs)
    (PACKS / "mobs.db").unlink(missing_ok=True)
    (PACKS / "mobs-q-t.db").unlink(missing_ok=True)
    for pack, docs in pack_map.items():
        write_pack(f"{pack}.db", docs)
    write_pack("neighborhoods.db", journals)
    (PACKS / "gear-consumables.db").unlink(missing_ok=True)

    macro_command = '''// GM-only broadcast. The module listener displays this badge to every connected player for five seconds.
if (!game.user?.isGM) {
  ui.notifications.warn("Only the GM can flash the achievement badge.");
} else {
  game.socket.emit("module.carl-rpg-private-compendiums", {
    action: "flash-new-achievement",
    image: "https://assets.forge-vtt.com/6159b90bf8a8402a46d2fadc/DCC%20World/achievement-badge.webp",
    senderId: game.user.id,
    duration: 5000
  });
}'''
    macro = {"_id": "dccnewachievement01", "name": "Flash New Achievement", "type": "script",
             "img": "https://assets.forge-vtt.com/6159b90bf8a8402a46d2fadc/DCC%20World/achievement-badge.webp", "command": macro_command,
             "author": None, "scope": "global", "folder": None, "sort": 0, "ownership": {"default": 0},
             "flags": {"carl-rpg-private-compendiums": {"purpose": "flash the New Achievement image to connected player clients for five seconds"}}}
    write_pack("macros.db", [macro])

    module_path = ROOT / "module.json"
    module = json.loads(module_path.read_text(encoding="utf-8"))
    module["version"] = "1.0.3"
    module["socket"] = True
    module["description"] = "Organized Carl-RPG mobs, mundane and magical equipment, consumables, achievements, loot boxes, four Floor 1-2 neighborhoods, and a GM achievement-flash macro. Item bonuses are stored as structured Carl-RPG effects."
    module["download"] = "https://github.com/Kellender13/carl-rpg-private-compendiums/releases/latest/download/Carl-RPG-Private-Compendiums-v1.0.3.zip"
    module["packs"] = [
        {"name":"mobs-a-d","label":"Carl-RPG Mobs - A to D","path":"packs/mobs-a-d.db","type":"Actor","system":"carl-rpg"},
        {"name":"mobs-e-h","label":"Carl-RPG Mobs - E to H","path":"packs/mobs-e-h.db","type":"Actor","system":"carl-rpg"},
        {"name":"mobs-i-l","label":"Carl-RPG Mobs - I to L","path":"packs/mobs-i-l.db","type":"Actor","system":"carl-rpg"},
        {"name":"mobs-m-p","label":"Carl-RPG Mobs - M to P","path":"packs/mobs-m-p.db","type":"Actor","system":"carl-rpg"},
        {"name":"mobs-q-r","label":"Carl-RPG Mobs - Q to R","path":"packs/mobs-q-r.db","type":"Actor","system":"carl-rpg"},
        {"name":"mobs-s-t","label":"Carl-RPG Mobs - S to T","path":"packs/mobs-s-t.db","type":"Actor","system":"carl-rpg"},
        {"name":"mobs-u-z","label":"Carl-RPG Mobs - U to Z","path":"packs/mobs-u-z.db","type":"Actor","system":"carl-rpg"},
        {"name":"mundane-gear","label":"Carl-RPG Items - Mundane Gear","path":"packs/mundane-gear.db","type":"Item","system":"carl-rpg"},
        {"name":"mundane-weapons","label":"Carl-RPG Items - Mundane Weapons","path":"packs/mundane-weapons.db","type":"Item","system":"carl-rpg"},
        {"name":"mundane-armor","label":"Carl-RPG Items - Mundane Armor","path":"packs/mundane-armor.db","type":"Item","system":"carl-rpg"},
        {"name":"magical-gear","label":"Carl-RPG Items - Unique Magical Gear","path":"packs/magical-gear.db","type":"Item","system":"carl-rpg"},
        {"name":"magical-weapons","label":"Carl-RPG Items - Magical Weapons","path":"packs/magical-weapons.db","type":"Item","system":"carl-rpg"},
        {"name":"magical-armor","label":"Carl-RPG Items - Magical Armor","path":"packs/magical-armor.db","type":"Item","system":"carl-rpg"},
        {"name":"generic-enchanted","label":"Carl-RPG Items - Generic Enchanted Templates","path":"packs/generic-enchanted.db","type":"Item","system":"carl-rpg"},
        {"name":"consumables-potions","label":"Carl-RPG Items - Potions and Doses","path":"packs/consumables-potions.db","type":"Item","system":"carl-rpg"},
        {"name":"consumables-scrolls","label":"Carl-RPG Items - Scrolls","path":"packs/consumables-scrolls.db","type":"Item","system":"carl-rpg"},
        {"name":"consumables-other","label":"Carl-RPG Items - Other Consumables","path":"packs/consumables-other.db","type":"Item","system":"carl-rpg"},
        {"name":"skills-spells","label":"Carl-RPG Compendiums - Skills and Spells","path":"packs/skills-spells.db","type":"Item","system":"carl-rpg"},
        {"name":"classes-races","label":"Carl-RPG Compendiums - Classes and Races","path":"packs/classes-races.db","type":"Item","system":"carl-rpg"},
        {"name":"achievements","label":"Carl-RPG Compendiums - Achievements","path":"packs/achievements.db","type":"Item","system":"carl-rpg"},
        {"name":"lootboxes","label":"Carl-RPG Compendiums - Loot Boxes","path":"packs/lootboxes.db","type":"Actor","system":"carl-rpg"},
        {"name":"neighborhoods","label":"Carl-RPG Compendiums - Floor 1 and 2 Neighborhoods","path":"packs/neighborhoods.db","type":"JournalEntry","system":"carl-rpg"},
        {"name":"macros","label":"Carl-RPG Macros","path":"packs/macros.db","type":"Macro","system":"carl-rpg"},
    ]
    module_path.write_text(json.dumps(module, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    changelog = ROOT / "CHANGELOG.md"
    old = changelog.read_text(encoding="utf-8")
    if "## 1.0.3" not in old:
        changelog.write_text("## 1.0.3\n\n- Refined the neighborhood PDF layout to keep every section and footer within its page.\n- Added four original Floor 1-2 neighborhood Journal compendiums, 12 mobs with attacks, and 12 tiered treasure items.\n- Split the mixed gear pack into mundane equipment, unique magical gear, generic enchanted templates, and separate potion, scroll, and other-consumable packs.\n- Grouped mobs alphabetically across seven packs.\n- Converted supported explicit item stat, skill, damage-resistance, evade, resource, and damage-type resistance grants into Carl-RPG structured ChangeEntry effects.\n- Added the five-second GM achievement-flash macro.\n\n" + old, encoding="utf-8")
    pdf = make_pdf()
    print(json.dumps({"version":module["version"], "sourceItems":len(gear), "newItems":len(new_items), "activeChanges":active_count,
                      "packCounts":category_counts, "totalMobs":len(mobs), "newMobs":len(new_mobs), "neighborhoods":len(journals), "pdf":str(pdf)}, ensure_ascii=False))


if __name__ == "__main__":
    main()

