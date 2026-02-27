"""Scene texture generation for the Imagination Layer.

Generates plausible, non-plot physical details (ambient sounds, minor
objects, lighting quirks, smells, micro-events, irrelevant details) for
each scene.  Designed to make the world feel lived-in without sacrificing
realism or continuity.

Key properties:
- Seeded RNG per scene_id so re-runs are stable.
- Blue-noise anti-repetition across nearby scenes.
- Surprise-budget control: limits "non-obvious" items per scene.
- Candidate pools from location YAML or built-in generic pools.
- Forbidden-pattern filter removes clichéd or symbolic language.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from harness.models import SceneTexture, TexturePolicy

# ---------------------------------------------------------------------------
# Generic candidate pools keyed by site_type
# ---------------------------------------------------------------------------

_POOLS: Dict[str, Dict[str, List[str]]] = {
    "security_institution": {
        "ambient_sounds": [
            "a ventilation fan cycling on",
            "distant footsteps in a corridor",
            "a door closing one floor down",
            "the hum of fluorescent lights",
            "a cart rolling past outside",
            "someone clearing a throat in the hallway",
            "a phone ringing twice and stopping",
            "intermittent keyboard clicks through the wall",
            "the click of a relay switch",
            "water moving through pipes behind the wall panel",
        ],
        "minor_objects": [
            "a plastic pen cap on the floor near the leg of a chair",
            "a ring-stain left by a mug on the table surface",
            "a folded paper towel wedged under a table leg",
            "a strip of tape over a cable on the baseboard",
            "an empty paper cup in the waste bin",
            "a red binder spine visible on the shelf",
            "a sticky note that had lost its adhesion, lying flat",
            "a ballpoint pen with a chewed cap on the desk",
            "a smudge on the glass insert of the door",
            "a short stack of blank forms in a tray",
            "a metal staple remover on the corner of the desk",
            "a length of telephone cord coiled on the floor",
            "a small rubber stopper under the door",
            "a handwritten label on a filing cabinet drawer",
            "a lint roller resting on a chair seat",
        ],
        "lighting_quirks": [
            "one ceiling fixture flickering every few minutes",
            "a yellowish cast from aged bulbs",
            "a narrow strip of daylight under the door",
            "a desk lamp angled down too steeply",
            "the overhead light switch left off, the lamp carrying the room",
        ],
        "smells": [
            "a faint cleaning fluid scent from the floor",
            "stale coffee from somewhere down the hall",
            "the dry warmth of forced-air heating",
            "a residual smell of printed paper",
            "recycled office air, nothing particular",
        ],
        "micro_events": [
            "a moth circling the ceiling fixture slowly",
            "a fly landing on the edge of the table and walking in a small circle",
            "a door somewhere down the hallway opening and closing without a voice following",
            "a light bulb in the corner buzzing briefly then going silent",
            "a ceiling tile with a water stain at one edge, barely noticeable",
        ],
        "irrelevant_details": [
            "the chair seat wobbled slightly when weight shifted to the right",
            "the clock on the wall ran two minutes fast",
            "the window latch had been painted over at some point and wouldn't turn",
            "one of the fluorescent tubes had been replaced with a slightly cooler color temperature",
            "a fire safety notice pinned to the wall had the corner curling back",
            "the floor tiles near the door were slightly darker from foot traffic",
            "the room number stenciled on the door was off-center by half a centimeter",
            "a second outlet on the far wall had a strip of tape over it",
            "the rubber feet on one chair leg had worn away entirely",
            "one venetian blind slat was bent at a right angle halfway down",
        ],
    },
    "coastal_residence": {
        "ambient_sounds": [
            "surf noise reaching the room as a low, even wash",
            "a gull calling once and not repeating",
            "a shutter moving in the wind",
            "the sound of someone raking gravel outside",
            "wind in the eaves, in occasional gusts",
            "the creak of the house adjusting to temperature change",
            "an outdoor light fixture clicking as it expanded in afternoon heat",
            "a boat engine in the distance, growing then fading",
            "a dog barking once, far off, down the shore",
        ],
        "minor_objects": [
            "a ring of dried salt on the windowsill",
            "a pair of binoculars left on the sill, lenses facing in",
            "a tide chart pinned inside a cabinet door",
            "a length of rope coiled near the door, the nautical kind",
            "a bar of sand on the threshold from a shoe heel",
            "a glass of water with a mineral ring at the midpoint",
            "two mismatched throw pillows stacked on one end of the sofa",
            "an empty coffee press still on the kitchen counter",
            "a local newspaper folded to the weather page",
            "a sand dollar on the windowsill, bleached white",
            "a damp towel hung over the back of a chair",
            "a bucket under the sink with no visible purpose",
        ],
        "lighting_quirks": [
            "afternoon light at a shallow angle through the blinds",
            "a reflection off the water casting moving lines on the ceiling",
            "a table lamp left on from the previous occupant",
            "gray natural light from overcast sky through large windows",
            "strong direct sun on the floor from the south-facing window",
        ],
        "smells": [
            "a faint brine smell from the open window",
            "cedar from the closet door left open",
            "something fried from earlier in the kitchen that hadn't cleared",
            "fresh paint on the exterior trim drifting in",
            "damp wood, mild, not unpleasant",
        ],
        "micro_events": [
            "a curtain moving in a breeze too light to feel",
            "a fly entering through the screen gap and heading for the window opposite",
            "a gull landing on the railing outside, visible through the glass, then leaving",
            "a shadow crossing the window as someone walked on the path outside",
            "a small amount of sand shifting on the sill when the window frame was touched",
        ],
        "irrelevant_details": [
            "the window latch didn't seat and required an extra quarter turn",
            "the left sofa cushion had a faint indentation from long use",
            "the lamp cord was too short and the lamp sat a foot from the outlet",
            "one of the dining chairs didn't match the others",
            "the cabinet above the range had contact paper coming loose at the corner",
            "a local calendar on the wall was three months behind",
            "the bathroom door didn't latch unless you lifted the handle",
            "the kitchen faucet needed an extra twist to stop dripping",
        ],
    },
    "retreat_compound": {
        "ambient_sounds": [
            "a generator humming at a low frequency beyond the building",
            "a vehicle idling in the distance and then shutting off",
            "gravel crunching underfoot outside the window at regular intervals",
            "a radio transmission, too faint to make out, somewhere in the building",
            "wind through pine trees, directional, not constant",
            "two men talking outside in clipped exchanges, too low to hear clearly",
            "a helicopter in the far distance, not approaching",
            "a door seal compressing somewhere — the slow pneumatic kind",
        ],
        "minor_objects": [
            "a briefing folder still on the table from the previous meeting",
            "a water pitcher, half full, with no glasses nearby",
            "a satellite phone in its cradle on the credenza",
            "a folded topographic printout on the corner of the desk",
            "a power strip with most outlets occupied by phone chargers",
            "a wastebasket with a single page crumpled inside",
            "a mug with residue dried on the inside",
            "a wall-mounted clock with a second hand that ticked visibly",
            "a felt-tip marker without its cap on the whiteboard shelf",
            "a yellow legal pad with a few handwritten lines on the top page",
            "a large-format map on the wall with no markings visible from across the room",
        ],
        "lighting_quirks": [
            "recessed lighting that didn't fully reach the corners",
            "a motion sensor light in the corridor that turned off on a timer",
            "blackout curtains that blocked all natural light except at the seams",
            "a work lamp on the desk aimed at papers",
            "two floor lamps set low, the overhead off",
        ],
        "smells": [
            "machine oil from the generator, faint, carried in through the HVAC",
            "coffee from an urn in the adjacent room",
            "recirculated, filtered, neutral — nothing",
            "a cleaning product, institutional, familiar",
            "pine from outside when the door was open, dissipating fast",
        ],
        "micro_events": [
            "a light on a communication panel blinking amber then going green",
            "someone visible through the glass partition walking from one room to another without stopping",
            "a car door closing in the parking area outside, once",
            "the water pitcher condensing a ring onto the table over the course of the meeting",
            "a security camera in the corner moving a few degrees and stopping",
        ],
        "irrelevant_details": [
            "the chair adjusted down an inch by itself when sat in hard",
            "one ceiling tile was slightly lower than the others",
            "the conference table had a hairline crack in the veneer along the near edge",
            "the clock on the wall was set to Moscow time, not local",
            "a coat hook near the door had three hooks but no coats",
            "the carpet had a worn path from the door to the desk",
            "the light switch was a rocker type, not a toggle, unusual for a government building",
        ],
    },
    "operational_residence": {
        "ambient_sounds": [
            "a telephone ringing in another room, answered quickly",
            "staff footsteps, purposeful, from the hallway",
            "a printer running somewhere in the building",
            "a door closing with the clack of a magnetic lock",
            "air conditioning pushing cold air from the ceiling vent",
            "the creak of a corridor floorboard under weight",
            "a television playing several doors down, just the cadence of it",
            "a light switch being thrown outside the door",
        ],
        "minor_objects": [
            "a glass of water on the side table with a paper coaster under it",
            "a tray with an untouched pastry from morning still on the credenza",
            "a standing ashtray near the balcony door, emptied but smelling of old use",
            "a crystal decanter on the shelf, a third full",
            "a leather portfolio left closed on the ottoman",
            "a thin-tipped pen resting across a notepad",
            "a phone handset on the desk with the receiver slightly off-angle",
            "two chairs with a lamp table between them, the lamp off",
            "a housekeeping card hanging on the inside door handle",
            "a folded newspaper on the low table, sports section up",
        ],
        "lighting_quirks": [
            "curtains drawn against afternoon sun, the room lit by lamps only",
            "one lamp burned out, the room asymmetrically lit",
            "strong light from the window falling directly on the chair opposite",
            "a dimmer set to three-quarters, neither bright nor dim",
            "late afternoon sun at a low angle hitting the mirror directly",
        ],
        "smells": [
            "fresh linens from a housekeeping change that morning",
            "a faint cologne residue near the bureau — faded, not current",
            "something heated and savory from a kitchen below",
            "the dry, neutral smell of a climate-controlled room",
            "fresh flowers on the side table, mild, not heavy",
        ],
        "micro_events": [
            "a housekeeper briefly visible through the door gap carrying towels, not stopping",
            "a car alarm activating briefly outside and stopping before anyone reacted",
            "a notification vibrating a phone on a table across the room",
            "a pigeon landing on the windowsill and leaving after a few seconds",
            "the ice maker in the minibar cycling once and going quiet",
        ],
        "irrelevant_details": [
            "the television remote had been placed on top of the television",
            "one lamp cord didn't reach the outlet and used an extension cable taped to the baseboard",
            "the closet door had a slight warp at the top that kept it from closing flush",
            "the minibar was locked with a key that was still in the lock",
            "the balcony door required lifting while turning to open",
            "the mirror on the bureau leaned a degree forward, off true",
            "the mattress had a faint squeak at the far corner",
            "the safe in the closet was already open and empty",
        ],
    },
    "luxury_containment": {
        "ambient_sounds": [
            "silence — proper engineered quiet, not natural",
            "a heat pump kicking on at very low volume",
            "footsteps outside the door that paused and then resumed without entry",
            "a door closing several rooms away with no echo",
            "the almost-inaudible hiss of HVAC at maximum filtration",
            "a phone call audible from the room next door — voice, not words",
            "a door lock releasing electronically, somewhere in the hall",
        ],
        "minor_objects": [
            "an untouched fruit bowl on the kitchen counter",
            "a book placed spine-up and left open on the side table",
            "a power adapter cable coiled on the desk without a device",
            "a second pillow folded in thirds on top of the first",
            "a folded piece of notepaper on the desk, blank side up",
            "a toiletry kit left on the vanity, closed",
            "a bath sheet folded precisely and placed on the chair",
            "a tablet propped up on the nightstand, screen dark",
            "two mugs on the kitchen counter, one used, one not",
            "a small stone sphere on the sill moved from its usual place",
        ],
        "lighting_quirks": [
            "smart lighting set to a neutral white that didn't favor the room's furnishings",
            "blackout roller shades deployed, the room lit by recessed lighting only",
            "motion-sensor under-cabinet lights activating when the kitchen was approached",
            "no visible light switches — touch panels only",
            "a gooseneck reading lamp at the desk set too low for the chair across",
        ],
        "smells": [
            "nothing — sealed environment with HEPA-level filtration",
            "a mild hotel-standard fragrance from the HVAC system",
            "something floral from a diffuser that had been running too long",
            "fresh coffee from a pod machine on the counter",
            "clean, barely warm air from the vents",
        ],
        "micro_events": [
            "a light in the hallway visible under the door going off and not coming back on",
            "the tablet screen activating briefly then going dark",
            "a notification light on the desk phone blinking twice and stopping",
            "two knocks, then silence, no answer attempted",
            "a housekeeping cart audible in the hallway and then moving away",
        ],
        "irrelevant_details": [
            "the thermostat had been set to 19°C and the room was currently 21°C",
            "the main light panel had nine settings, none labeled",
            "the tablet was registered to a previous guest's account",
            "the clock on the microwave was blinking 12:00",
            "the safe in the closet still had the default pin set",
            "one decorative cushion had been placed on the floor beside the sofa, not on it",
            "the bathroom vent timer was still running from several hours earlier",
            "the welcome card on the desk was addressed to the wrong name",
        ],
    },
    # -----------------------------------------------------------------------
    # Texture profile: PUTIN_CONTROLLED_SPACE
    # High authority, near-zero entropy. Control expressed through absence of
    # randomness. Details are deliberate, surveillance-ambient, impersonal.
    # -----------------------------------------------------------------------
    "putin_controlled_space": {
        "ambient_sounds": [
            "HVAC airflow held at a continuous near-inaudible level",
            "a door sealed in the corridor — soft, pressurized, definitive",
            "distant mechanical hum from building systems, steady and impersonal",
            "engineered silence: no ambient noise filled the space",
            "a security lock disengaging in another room, audible only as a faint mechanism",
            "no incidental sound from staff — the building operated without audible personnel",
            "the ventilation adjusted a fraction, perceptible only in complete stillness",
        ],
        "minor_objects": [
            "a secure telephone on the desk, handset precisely seated in its cradle",
            "a sealed folder placed at the center of the table, unmarked",
            "a single pen aligned with the desk edge, parallel to the surface",
            "a crystal water glass set at an exact distance from the chair",
            "a thin leather portfolio, closed, on the credenza",
            "a document tray containing a single folded page, centered",
            "surfaces cleared of anything not placed there by design",
            "two chairs positioned at a calculated angle to the desk — not casual",
        ],
        "lighting_quirks": [
            "indirect lighting layered from concealed sources, no visible fixtures",
            "light levels even across all surfaces — no shadow gradient from a single source",
            "consistent warm-neutral color temperature that did not shift with the hour",
            "illumination suggesting permanent afternoon — no cue to time of day",
            "light that came from everywhere and cast no strong shadow",
        ],
        "smells": [
            "filtered air carrying no detectable scent",
            "a trace of polished wood — faint, unspecific",
            "neutral temperature-controlled air: nothing biological, nothing chemical",
            "the faint suggestion of leather from the chair, nothing more",
        ],
        "micro_events": [
            "a status light on a concealed panel shifted once and returned to steady",
            "lighting adjusted by a fraction — imperceptible unless watching closely",
            "a door in the corridor sealed with a soft, pressurized sound",
            "a screen on the credenza activated for a moment and went dark",
            "silence deepened after a distant mechanism finished its cycle",
        ],
        "irrelevant_details": [
            "the room's stillness felt maintained rather than incidental",
            "the spacing between objects suggested routine inspection and exact reset",
            "nothing appeared displaced or improvised — the room had no texture of use",
            "the chair's weight and position implied it had not been moved in some time",
            "every surface was clear except for objects placed with evident intention",
        ],
    },
    # -----------------------------------------------------------------------
    # Texture profile: CONTROLLED_CAPTIVITY
    # Comfort-forward, low-entropy. Freedom implied but structurally absent.
    # Details reinforce containment without overt restriction signals.
    # -----------------------------------------------------------------------
    "controlled_captivity": {
        "ambient_sounds": [
            "soft HVAC airflow — consistent, unobtrusive, the room's only sound",
            "footsteps in the hallway that paused briefly outside and moved on without entry",
            "a door closing somewhere in the building — soft, but with a definitive seal",
            "distant building activity from a floor above, unidentifiable, not urgent",
            "the faint electrical hum of the room's systems — refrigerator, recessed lighting",
            "no traffic noise, no street cues — the outside world was absent from the acoustics",
            "an elevator operating several floors away, audible only as mechanical movement",
        ],
        "minor_objects": [
            "a selection of books on the shelf — unremarkable titles, nothing unexpected",
            "personal care items on the bathroom shelf, arranged without improvisation",
            "a folded bath sheet on the chair by the door, placed there before arrival",
            "a tray on the side table with a glass and a carafe, nothing else",
            "bedding turned down at a precise angle, unhurried and deliberate",
            "a tablet propped on the desk, screen dark, no notification pending",
            "a bowl of fruit on the kitchen counter, untouched from when it was placed",
        ],
        "lighting_quirks": [
            "warm indirect lighting from concealed sources — clinical in coverage, soft in tone",
            "no overhead light; lamps and recessed strips provided even, shadowless illumination",
            "lighting had shifted to a warmer tone at a fixed hour, without being asked",
            "natural-light simulation from diffused panels — present, neutral, not time-specific",
            "brightness comfortable but never energizing — designed to calm, not to engage",
        ],
        "smells": [
            "clean air with a faint domestic neutrality — laundry, perhaps, or nothing",
            "filtered air without the sterility of a clinical environment",
            "a mild scent of clean linens from the bed, unremarkable and reassuring",
            "no cooking smells, no chemical odors — the air carried only its own temperature",
        ],
        "micro_events": [
            "footsteps passed outside the door without pausing long enough to knock",
            "the lock engaged softly after the door closed — not audible unless expected",
            "lighting shifted slightly warmer without visible adjustment or stated reason",
            "a tray appeared on the low table with no sound of arrival preceding it",
            "the elevator operated somewhere below; its arrival chime was absent",
            "a notification light on the desk phone blinked once and did not repeat",
        ],
        "irrelevant_details": [
            "the window offered light; the mechanism for opening it was not visible",
            "no clock was present in the main room",
            "the door handle operated from the outside without a visible key on the inside",
            "the furniture was well-chosen and heavy — nothing shifted or scraped",
            "the bathroom mirror was angled to reflect the door, not the vanity",
            "the exit felt available without feeling inviting",
        ],
    },
}
_POOLS["unknown"] = _POOLS["security_institution"]

# Obviousness tags: items marked "non_obvious" count against surprise_budget.
# Lower score = more surprising / less clichéd.
_OBVIOUSNESS: Dict[str, float] = {
    # obvious things most readers expect in these rooms
    "a ventilation fan cycling on": 0.9,
    "the hum of fluorescent lights": 0.85,
    "distant footsteps in a corridor": 0.8,
    "surf noise reaching the room as a low, even wash": 0.85,
    "silence — proper engineered quiet, not natural": 0.7,
    # non-obvious / specific
    "a moth circling the ceiling fixture slowly": 0.3,
    "one venetian blind slat was bent at a right angle halfway down": 0.2,
    "a length of telephone cord coiled on the floor": 0.25,
    "the clock on the wall was set to Moscow time, not local": 0.15,
    "the tablet was registered to a previous guest's account": 0.2,
    "a tide chart pinned inside a cabinet door": 0.3,
    "a bar of sand on the threshold from a shoe heel": 0.25,
}

_DEFAULT_OBVIOUSNESS = 0.6  # assumed for items without an explicit tag


# Entropy governor patterns. If control is high / tolerance low, these details
# are rejected and replaced with control-consistent alternatives.
_ENTROPY_FORBIDDEN_PATTERNS: Dict[str, List[re.Pattern[str]]] = {
    "broken_fixtures": [
        re.compile(r"\bflicker\w*\b", re.IGNORECASE),
        re.compile(r"\bbuzz\w*\b", re.IGNORECASE),
        re.compile(r"\bburned out\b", re.IGNORECASE),
        re.compile(r"\bbent\b", re.IGNORECASE),
        re.compile(r"\bwater stain\b", re.IGNORECASE),
        re.compile(r"\bcrack\w*\b", re.IGNORECASE),
        re.compile(r"\bwarp\w*\b", re.IGNORECASE),
        re.compile(r"\bwobble\w*\b", re.IGNORECASE),
        re.compile(r"\bsqueak\w*\b", re.IGNORECASE),
        re.compile(r"\bdrip\w*\b", re.IGNORECASE),
    ],
    "mismatched_lighting": [
        re.compile(r"\byellowish cast\b", re.IGNORECASE),
        re.compile(r"\bcooler color temperature\b", re.IGNORECASE),
        re.compile(r"\basymmetrically lit\b", re.IGNORECASE),
        re.compile(r"\bdidn't fully reach the corners\b", re.IGNORECASE),
    ],
    "stray_objects": [
        re.compile(r"\bon the floor\b", re.IGNORECASE),
        re.compile(r"\bwedged under\b", re.IGNORECASE),
        re.compile(r"\bextension cable taped\b", re.IGNORECASE),
        re.compile(r"\bempty paper cup\b", re.IGNORECASE),
        re.compile(r"\bsticky note\b", re.IGNORECASE),
        re.compile(r"\btape over\b", re.IGNORECASE),
        re.compile(r"\bwithout its cap\b", re.IGNORECASE),
    ],
    "uncontrolled_noise": [
        re.compile(r"\bcar alarm\b", re.IGNORECASE),
        re.compile(r"\bradio transmission\b", re.IGNORECASE),
        re.compile(r"\btelevision\b", re.IGNORECASE),
        re.compile(r"\bhum of fluorescent\b", re.IGNORECASE),
    ],
    "maintenance_failures": [
        re.compile(r"\bdidn't latch\b", re.IGNORECASE),
        re.compile(r"\bwouldn't turn\b", re.IGNORECASE),
        re.compile(r"\bblinking 12:00\b", re.IGNORECASE),
        re.compile(r"\bkept it from closing\b", re.IGNORECASE),
    ],
    "random_staff_movement": [
        re.compile(r"\bhousekeep\w*\b", re.IGNORECASE),
        re.compile(r"\bsomeone visible through\b", re.IGNORECASE),
        re.compile(r"\btwo men talking\b", re.IGNORECASE),
        re.compile(r"\bsomeone clearing a throat\b", re.IGNORECASE),
        re.compile(r"\bmoth\b", re.IGNORECASE),
        re.compile(r"\bfly\b", re.IGNORECASE),
        re.compile(r"\bpigeon\b", re.IGNORECASE),
    ],
}

_CONTROLLED_REPLACEMENTS: Dict[str, List[str]] = {
    "ambient_sounds": [
        "silence — monitored, uninterrupted, and intentional",
        "distant, damped footfall that passed without pause",
        "the HVAC system held a steady, near-inaudible airflow",
    ],
    "minor_objects": [
        "every visible object appeared deliberately placed and aligned",
        "a single writing instrument rested parallel to the edge of the desk",
        "a folded document sat centered on the table, untouched",
    ],
    "lighting_quirks": [
        "silent indirect lighting layered across the room with no visible flicker",
        "shadow gradients came from deliberate layered lighting, not bulb mismatch",
        "light levels remained exact and even across all surfaces",
    ],
    "smells": [
        "filtered air carried no distinct scent",
        "a neutral, precisely climate-controlled atmosphere held steady",
    ],
    "micro_events": [
        "a status light shifted once on a concealed panel and returned to steady",
        "a reflection moved across a perfectly sealed window and vanished",
        "no movement occurred without clear purpose",
    ],
    "irrelevant_details": [
        "the room's stillness felt maintained rather than incidental",
        "the spacing of objects suggested routine inspection and exact reset",
        "nothing appeared out of place long enough to become noticeable",
    ],
}


_ENTROPY_LEVEL_PATTERNS: Dict[str, List[re.Pattern[str]]] = {
    "high": [
        # maintenance / failure / randomness
        re.compile(r"\bflicker\w*\b", re.IGNORECASE),
        re.compile(r"\bbuzz\w*\b", re.IGNORECASE),
        re.compile(r"\bbroken\b", re.IGNORECASE),
        re.compile(r"\bwobbl\w*\b", re.IGNORECASE),
        re.compile(r"\bwater stain\b", re.IGNORECASE),
        re.compile(r"\bhandwritten label\b", re.IGNORECASE),
        re.compile(r"\bclutter\b", re.IGNORECASE),
        re.compile(r"\bcoffee\b", re.IGNORECASE),
        re.compile(r"\bcart\b", re.IGNORECASE),
        re.compile(r"\bhousekeep\w*\b", re.IGNORECASE),
        re.compile(r"\bstaff\b", re.IGNORECASE),
        re.compile(r"\bmakeshift\b", re.IGNORECASE),
        re.compile(r"\bunsecured cable\w*\b", re.IGNORECASE),
        re.compile(r"\bmoth\b", re.IGNORECASE),
        re.compile(r"\bfly\b", re.IGNORECASE),
    ],
    "medium": [
        re.compile(r"\bring\-stain\b", re.IGNORECASE),
        re.compile(r"\bcurling back\b", re.IGNORECASE),
        re.compile(r"\bpainted over\b", re.IGNORECASE),
        re.compile(r"\boff\-center\b", re.IGNORECASE),
        re.compile(r"\bworn\b", re.IGNORECASE),
    ],
}


# ---------------------------------------------------------------------------
# TextureMemory — thin persistence layer
# ---------------------------------------------------------------------------

class TextureMemory:
    """Stores recently used texture items to enable anti-repetition."""

    MEMORY_FILE = ".texture_memory.json"

    def __init__(self, workspace_root: Path):
        self._path = workspace_root / self.MEMORY_FILE
        self._data: Dict[str, List[Dict[str, Any]]] = {
            "ambient_sounds": [],
            "minor_objects": [],
            "micro_events": [],
            "irrelevant_details": [],
            "lighting_quirks": [],
            "smells": [],
        }
        self._load()

    def _load(self) -> None:
        if self._path.exists():
            try:
                raw = json.loads(self._path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for key in self._data:
                        if key in raw and isinstance(raw[key], list):
                            self._data[key] = raw[key]
            except (json.JSONDecodeError, OSError):
                pass

    def save(self) -> None:
        try:
            self._path.write_text(
                json.dumps(self._data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    def get_recent(self, category: str, window: int) -> List[str]:
        """Return text of items used within the last *window* entries."""
        entries = self._data.get(category, [])
        return [e["text"] for e in entries[-window:]]

    def record(self, category: str, text: str, scene_id: str) -> None:
        """Append an item to the category history."""
        entries = self._data.setdefault(category, [])
        entries.append({
            "text": text,
            "scene_id": scene_id,
            "timestamp": datetime.now(tz=timezone.utc).isoformat(),
        })
        # Trim to last 50 entries per category to avoid unbounded growth.
        self._data[category] = entries[-50:]

    def record_texture(self, texture: SceneTexture, scene_id: str) -> None:
        """Record all fields from a SceneTexture into memory."""
        for s in texture.ambient_sounds:
            self.record("ambient_sounds", s, scene_id)
        for o in texture.minor_objects:
            self.record("minor_objects", o, scene_id)
        if texture.micro_event:
            self.record("micro_events", texture.micro_event, scene_id)
        if texture.irrelevant_detail:
            self.record("irrelevant_details", texture.irrelevant_detail, scene_id)
        if texture.lighting_quirk:
            self.record("lighting_quirks", texture.lighting_quirk, scene_id)
        if texture.smell_or_air:
            self.record("smells", texture.smell_or_air, scene_id)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_seed(scene_id: str, room_id: str, time_of_day: str) -> int:
    """Deterministic seed from scene metadata."""
    raw = f"{scene_id}|{room_id}|{time_of_day}"
    digest = hashlib.md5(raw.encode()).hexdigest()
    return int(digest[:8], 16)


def _passes_banned(text: str, policy: TexturePolicy) -> bool:
    """Return True if text does NOT match any banned pattern."""
    all_patterns = policy.banned_patterns + policy.banned_symbols
    for pat in all_patterns:
        try:
            if re.search(pat, text, re.IGNORECASE):
                return False
        except re.error:
            pass
    return True


def _keyword_overlap(a: str, b: str) -> float:
    """Cheap keyword-overlap similarity (0..1)."""
    words_a = set(re.findall(r"\b\w{4,}\b", a.lower()))
    words_b = set(re.findall(r"\b\w{4,}\b", b.lower()))
    if not words_a or not words_b:
        return 0.0
    return len(words_a & words_b) / min(len(words_a), len(words_b))


def _is_too_similar_to_recent(text: str, recent: List[str], threshold: float = 0.5) -> bool:
    """True if text shares too many keywords with any recent entry."""
    return any(_keyword_overlap(text, r) >= threshold for r in recent)


def _obviousness(text: str) -> float:
    return _OBVIOUSNESS.get(text, _DEFAULT_OBVIOUSNESS)


def _select(
    rng: random.Random,
    pool: List[str],
    n: int,
    recent: List[str],
    policy: TexturePolicy,
    surprise_budget_remaining: list,  # mutable [int]
    category: str,
    entropy_profile: Optional[Dict[str, float]],
) -> List[str]:
    """Pick *n* distinct items from *pool* applying all filters."""
    # Filter: remove banned, already used exactly, and too-similar items.
    candidates = [
        c for c in pool
        if _passes_banned(c, policy)
        and c not in recent
        and not _is_too_similar_to_recent(c, recent)
    ]

    if entropy_profile is not None:
        candidates = [
            c for c in candidates
            if not _violates_entropy_constraints(c, category, entropy_profile)
        ]

    if not candidates:
        # Fall back: only drop exact matches and banned.
        candidates = [
            c for c in pool
            if _passes_banned(c, policy) and c not in recent
        ]
        if entropy_profile is not None:
            candidates = [
                c for c in candidates
                if not _violates_entropy_constraints(c, category, entropy_profile)
            ]
    if not candidates:
        candidates = [c for c in pool if _passes_banned(c, policy)]
        if entropy_profile is not None:
            candidates = [
                c for c in candidates
                if not _violates_entropy_constraints(c, category, entropy_profile)
            ]
    if not candidates:
        candidates = _CONTROLLED_REPLACEMENTS.get(category, [])[:]

    # Sort by (desirability): prefer low-obviousness if budget allows.
    rng.shuffle(candidates)
    candidates.sort(key=lambda c: _obviousness(c))

    selected: List[str] = []
    for candidate in candidates:
        if len(selected) >= n:
            break
        obs = _obviousness(candidate)
        if obs < 0.5:  # "surprising"
            if surprise_budget_remaining[0] <= 0:
                continue  # skip — budget exhausted
            surprise_budget_remaining[0] -= 1
        selected.append(candidate)

    # If we still don't have enough, fill from any available.
    remaining = [c for c in candidates if c not in selected]
    while len(selected) < n and remaining:
        selected.append(remaining.pop(0))

    if len(selected) < n and entropy_profile is not None:
        replacement_pool = _CONTROLLED_REPLACEMENTS.get(category, [])
        replacement_pool = [
            x for x in replacement_pool
            if x not in selected and x not in recent and _passes_banned(x, policy)
        ]
        rng.shuffle(replacement_pool)
        while len(selected) < n and replacement_pool:
            selected.append(replacement_pool.pop(0))

    return selected


def _clamp01(value: Any, default: float) -> float:
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return default
    return max(0.0, min(1.0, numeric))


_HIGH_CONTROL_REGIMES: set = {
    "containment", "interrogation", "lockdown", "secure", "restricted", "protocol"
}


def _extract_entropy_profile(
    location_yaml: Optional[Dict[str, Any]],
    regime: Optional[str] = None,
    security_posture: Optional[float] = None,
    protocol_strictness: Optional[float] = None,
) -> Optional[Dict[str, float]]:
    """Build an entropy profile from location YAML and optional trajectory inputs.

    Inputs
    ------
    location_yaml:
        Dict with optional ``environment_control`` and ``owner_tolerance`` sub-dicts
        (from location_yaml.environment_control / location_yaml.owner_tolerance).
    regime:
        trajectory_state.meta_phase.regime — high-control regime names tighten
        entropy constraints even when location YAML is absent or permissive.
    security_posture:
        trajectory_state.cost_balances.security_posture [0..1] — high values
        raise access_control and lower intrusion_tolerance.
    protocol_strictness:
        trajectory_state.cost_balances.protocol_strictness [0..1] — high values
        reduce noise_tolerance and imperfection_tolerance.

    Returns None only when no data at all is available (no yaml, no trajectory).
    """
    env: Dict[str, Any] = {}
    tol: Dict[str, Any] = {}
    has_yaml = False

    if isinstance(location_yaml, dict):
        raw_env = location_yaml.get("environment_control")
        raw_tol = location_yaml.get("owner_tolerance")
        if isinstance(raw_env, dict):
            env = raw_env
            has_yaml = True
        if isinstance(raw_tol, dict):
            tol = raw_tol
            has_yaml = True

    has_trajectory = any(v is not None for v in (regime, security_posture, protocol_strictness))

    if not has_yaml and not has_trajectory:
        return None

    profile: Dict[str, float] = {
        "cleanliness": _clamp01(env.get("cleanliness"), 0.5),
        "maintenance_level": _clamp01(env.get("maintenance_level"), 0.5),
        "unpredictability": _clamp01(env.get("unpredictability"), 0.5),
        "access_control": _clamp01(env.get("access_control"), 0.5),
        "personalization": _clamp01(env.get("personalization"), 0.5),
        "imperfection_tolerance": _clamp01(tol.get("imperfection_tolerance"), 0.5),
        "noise_tolerance": _clamp01(tol.get("noise_tolerance"), 0.5),
        "intrusion_tolerance": _clamp01(tol.get("intrusion_tolerance"), 0.5),
    }

    # --- regime: high-control regimes enforce near-zero entropy regardless of yaml ---
    if regime and regime.lower() in _HIGH_CONTROL_REGIMES:
        profile["unpredictability"] = min(profile["unpredictability"], 0.15)
        profile["imperfection_tolerance"] = min(profile["imperfection_tolerance"], 0.15)
        profile["noise_tolerance"] = min(profile["noise_tolerance"], 0.2)

    # --- security_posture: raises access_control ceiling, lowers intrusion tolerance ---
    if security_posture is not None:
        sp = _clamp01(security_posture, 0.5)
        if sp > 0.7:
            profile["access_control"] = max(profile["access_control"], sp)
            profile["intrusion_tolerance"] = min(profile["intrusion_tolerance"], 1.0 - sp)

    # --- protocol_strictness: tightens noise and imperfection tolerance ---
    if protocol_strictness is not None:
        ps = _clamp01(protocol_strictness, 0.5)
        if ps > 0.7:
            profile["noise_tolerance"] = min(profile["noise_tolerance"], 1.0 - ps)
            profile["imperfection_tolerance"] = min(profile["imperfection_tolerance"], 1.0 - ps)

    return profile


def _profile_is_low_entropy(profile: Dict[str, float]) -> bool:
    return (
        profile["cleanliness"] >= 0.8
        and profile["maintenance_level"] >= 0.8
        and profile["unpredictability"] <= 0.2
        and profile["access_control"] >= 0.8
    )


def _classify_detail_entropy(text: str) -> str:
    """Classify a generated detail as low / medium / high entropy."""
    if any(p.search(text) for p in _ENTROPY_LEVEL_PATTERNS["high"]):
        return "high"
    if any(p.search(text) for p in _ENTROPY_LEVEL_PATTERNS["medium"]):
        return "medium"
    return "low"


def _violates_entropy_constraints(text: str, category: str, profile: Dict[str, float]) -> bool:
    detail_entropy = _classify_detail_entropy(text)

    # Design rule: if unpredictability is low, reject high-entropy details.
    if profile["unpredictability"] < 0.2 and detail_entropy == "high":
        return True

    if not _profile_is_low_entropy(profile):
        return False

    control_strict = profile["cleanliness"] >= 0.85 or profile["maintenance_level"] >= 0.85
    low_imperfection = profile["imperfection_tolerance"] <= 0.15
    low_noise = profile["noise_tolerance"] <= 0.2
    low_intrusion = profile["intrusion_tolerance"] <= 0.2

    checks: List[str] = []
    if control_strict and low_imperfection:
        checks.extend(["broken_fixtures", "mismatched_lighting", "stray_objects", "maintenance_failures"])
    if low_noise or profile["unpredictability"] <= 0.15:
        checks.append("uncontrolled_noise")
    if low_intrusion or profile["access_control"] >= 0.9:
        checks.append("random_staff_movement")

    # Weight by category so replacement remains semantically coherent.
    category_map = {
        "ambient_sounds": {"uncontrolled_noise", "random_staff_movement"},
        "minor_objects": {"stray_objects", "maintenance_failures"},
        "lighting_quirks": {"mismatched_lighting", "broken_fixtures"},
        "smells": {"maintenance_failures", "uncontrolled_noise"},
        "micro_events": {"random_staff_movement", "uncontrolled_noise", "broken_fixtures"},
        "irrelevant_details": {"broken_fixtures", "stray_objects", "maintenance_failures", "mismatched_lighting"},
    }
    active = [c for c in checks if c in category_map.get(category, set())]

    return any(p.search(text) for key in active for p in _ENTROPY_FORBIDDEN_PATTERNS[key])


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def _resolve_pools(
    site_type: str,
    location_yaml: Optional[Dict[str, Any]],
) -> Dict[str, List[str]]:
    """Merge generic pools with optional per-location pools."""
    base = {k: list(v) for k, v in _POOLS.get(site_type, _POOLS["unknown"]).items()}
    if location_yaml:
        extra = location_yaml.get("texture_pools", {})
        for cat, items in extra.items():
            if isinstance(items, list):
                base.setdefault(cat, [])
                # Prepend location-specific items (higher relevance).
                base[cat] = items + base[cat]
    return base


def generate_scene_texture(
    scene_id: str,
    room_id: str,
    time_of_day: str,
    site_type: str = "unknown",
    location_yaml: Optional[Dict[str, Any]] = None,
    policy: Optional[TexturePolicy] = None,
    texture_memory: Optional[TextureMemory] = None,
    regime: Optional[str] = None,
    security_posture: Optional[float] = None,
    protocol_strictness: Optional[float] = None,
) -> SceneTexture:
    """Generate scene texture for one scene.

    Parameters
    ----------
    scene_id:
        Unique identifier (e.g. scene filename stem).
    room_id:
        Room or location name (used for seeding and pool selection).
    time_of_day:
        String like "morning", "afternoon", "evening" (used for seeding).
    site_type:
        One of the pool keys; falls back to "unknown".
    location_yaml:
        Optional dict loaded from a per-location YAML with a ``texture_pools``
        key to inject location-specific candidates.  Also carries
        ``environment_control`` and ``owner_tolerance`` sub-dicts for entropy
        filtering.
    policy:
        TexturePolicy controlling strength, budgets, and bans.
    texture_memory:
        TextureMemory instance for anti-repetition lookups.
    regime:
        trajectory_state.meta_phase.regime — high-control values ("containment",
        "interrogation", "lockdown", etc.) suppress high-entropy details.
    security_posture:
        trajectory_state.cost_balances.security_posture [0..1].  Values above
        0.7 raise access_control and tighten intrusion_tolerance in the entropy
        profile.
    protocol_strictness:
        trajectory_state.cost_balances.protocol_strictness [0..1].  Values
        above 0.7 reduce noise_tolerance and imperfection_tolerance.

    Returns
    -------
    SceneTexture
    """
    if policy is None:
        policy = TexturePolicy()
    if policy.texture_strength == 0:
        return SceneTexture(provenance={"texture_strength": 0})

    seed = _make_seed(scene_id, room_id, time_of_day)
    rng = random.Random(seed)

    pools = _resolve_pools(site_type, location_yaml)
    entropy_profile = _extract_entropy_profile(
        location_yaml,
        regime=regime,
        security_posture=security_posture,
        protocol_strictness=protocol_strictness,
    )

    # Determine scale from texture_strength.
    # strength 1: minimal, 2: moderate, 3: rich
    n_sounds = {1: 1, 2: 2, 3: 3}.get(policy.texture_strength, 2)
    n_objects = {1: 2, 2: 3, 3: 5}.get(policy.texture_strength, 3)
    include_lighting = policy.texture_strength >= 2
    include_smell = policy.texture_strength >= 2
    include_micro = policy.texture_strength >= 1

    budget = [policy.surprise_budget]  # mutable counter

    window = policy.repetition_window

    # --- Ambient sounds ---
    recent_sounds = texture_memory.get_recent("ambient_sounds", window) if texture_memory else []
    sounds = _select(
        rng,
        pools.get("ambient_sounds", []),
        n_sounds,
        recent_sounds,
        policy,
        budget,
        "ambient_sounds",
        entropy_profile,
    )

    # --- Minor objects ---
    recent_objects = texture_memory.get_recent("minor_objects", window) if texture_memory else []
    objects = _select(
        rng,
        pools.get("minor_objects", []),
        n_objects,
        recent_objects,
        policy,
        budget,
        "minor_objects",
        entropy_profile,
    )

    # --- Lighting quirk ---
    lighting = ""
    if include_lighting and pools.get("lighting_quirks"):
        recent_lighting = texture_memory.get_recent("lighting_quirks", window) if texture_memory else []
        chosen = _select(
            rng,
            pools["lighting_quirks"],
            1,
            recent_lighting,
            policy,
            budget,
            "lighting_quirks",
            entropy_profile,
        )
        lighting = chosen[0] if chosen else ""

    # --- Smell or air ---
    smell = ""
    if include_smell and pools.get("smells"):
        recent_smells = texture_memory.get_recent("smells", window) if texture_memory else []
        chosen = _select(
            rng,
            pools["smells"],
            1,
            recent_smells,
            policy,
            budget,
            "smells",
            entropy_profile,
        )
        smell = chosen[0] if chosen else ""

    # --- Micro event ---
    micro = ""
    if include_micro and pools.get("micro_events"):
        recent_micro = texture_memory.get_recent("micro_events", window) if texture_memory else []
        chosen = _select(
            rng,
            pools["micro_events"],
            1,
            recent_micro,
            policy,
            budget,
            "micro_events",
            entropy_profile,
        )
        micro = chosen[0] if chosen else ""

    # --- Irrelevant detail (required) ---
    recent_irr = texture_memory.get_recent("irrelevant_details", window) if texture_memory else []
    irr_chosen = _select(
        rng,
        pools.get("irrelevant_details", []),
        policy.irrelevance_quota,
        recent_irr,
        policy,
        budget,
        "irrelevant_details",
        entropy_profile,
    )
    irrelevant = irr_chosen[0] if irr_chosen else ""

    # --- Forbidden words debug ---
    all_text = " ".join(sounds + objects + [lighting, smell, micro, irrelevant])
    hits: List[str] = []
    for pat in policy.banned_patterns + policy.banned_symbols:
        try:
            m = re.search(pat, all_text, re.IGNORECASE)
            if m:
                hits.append(m.group(0))
        except re.error:
            pass

    provenance = {
        "room_id": room_id,
        "time_of_day": time_of_day,
        "seed": seed,
        "site_type": site_type,
        "scene_id": scene_id,
        "sources_used": "location_yaml" if location_yaml and location_yaml.get("texture_pools") else "generic_pool",
        "texture_strength": policy.texture_strength,
        "surprise_budget_used": policy.surprise_budget - budget[0],
        "entropy_profile_active": bool(entropy_profile),
        "regime": regime,
        "security_posture": security_posture,
        "protocol_strictness": protocol_strictness,
    }

    return SceneTexture(
        ambient_sounds=sounds,
        minor_objects=objects,
        lighting_quirk=lighting,
        smell_or_air=smell,
        micro_event=micro,
        irrelevant_detail=irrelevant,
        forbidden_words_hits=hits,
        provenance=provenance,
    )


def load_location_yaml(room_id: str, workspace_root: Path) -> Optional[Dict[str, Any]]:
    """Try to load a per-location YAML from workspace/lore/locations/.

    Returns None if no matching file found.
    """
    loc_dir = workspace_root / "lore" / "locations"
    if not loc_dir.exists():
        return None
    slug = room_id.lower().replace(" ", "_").replace(",", "").replace("-", "_")
    for ext in (".yaml", ".yml"):
        p = loc_dir / f"{slug}{ext}"
        if p.exists():
            try:
                import yaml
                return yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            except Exception:
                pass
    return None


def infer_site_type(room_id: str) -> str:
    """Infer a site_type from the room_id string via keyword matching."""
    lower = room_id.lower()
    # High-authority, near-zero entropy spaces under direct personal control.
    if any(k in lower for k in (
        "inner_office", "inner office", "private_study", "private study",
        "private_office", "private office", "protocol_room", "protocol room",
        "sealed_conference", "sealed conference", "state_office", "state office",
        "senate_palace", "senate palace",
    )):
        return "putin_controlled_space"
    # Comfortable spaces where autonomy is structurally limited.
    if any(k in lower for k in (
        "guest_suite_monitored", "guest suite monitored", "assigned_suite", "assigned suite",
        "holding_suite", "holding suite", "monitored_suite", "monitored suite",
        "comfort_suite", "comfort suite", "protocol_suite", "protocol suite",
    )):
        return "controlled_captivity"
    if any(k in lower for k in ("beach", "coast", "dacha", "sochi", "bocharo", "sea", "resort")):
        return "coastal_residence"
    if any(k in lower for k in ("compound", "valdai", "retreat", "bunker", "forest")):
        return "retreat_compound"
    if any(k in lower for k in ("office", "kremlin", "ministry", "headquarter", "residence", "novo")):
        return "operational_residence"
    if any(k in lower for k in ("suite", "hotel", "apartment", "luxury", "villa")):
        return "luxury_containment"
    if any(k in lower for k in ("cell", "interrogat", "facility", "detention", "holding", "security")):
        return "security_institution"
    return "unknown"
