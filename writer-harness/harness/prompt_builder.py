from typing import Optional, List, TYPE_CHECKING
from harness.models import ContinuityLedger, StyleRules, TexturePolicy

if TYPE_CHECKING:
    from harness.models import SceneTexture, SceneIntent

if TYPE_CHECKING:
    from harness.consequence.models import BehaviorConstraints


def _format_regime_overrides(regime_overrides: dict) -> list[str]:
    lines: list[str] = []
    for key, values in regime_overrides.items():
        if isinstance(values, list):
            for value in values:
                lines.append(f"- {key}: {value}")
        else:
            lines.append(f"- {key}: {values}")
    return lines


def _is_intimacy_scene(ledger: ContinuityLedger, seed_text: str) -> bool:
    """Detect explicit user intent for a sex/intimacy scene."""
    text = f"{ledger.scene_goal}\n{seed_text}".lower()
    markers = (
        "sex scene",
        "sexual scene",
        "have sex",
        "fucking",
        "fuck scene",
        "they fuck",
        "make love",
        "hook up",
        "sleep with",
        "sleep together",
        "intimate sex",
        "intimacy scene",
        "intimate scene",
        "physical intimacy",
        "erotic scene",
        "explicit scene",
        "explicit sex",
        "on-page sex",
        "graphic sex",
        "sexual content",
        "sexual encounter",
        "oral sex",
        "blowjob",
        "cunnilingus",
        "handjob",
        "penetration",
        "intercourse",
        "climax together",
        "orgasm",
        "dominant",
        "submissive",
        "dom/sub",
    )
    return any(m in text for m in markers)


def _is_memory_scene(ledger: ContinuityLedger) -> bool:
    """True when this scene should be treated as a past-memory exception."""
    if getattr(ledger, "memory_flag", False):
        return True
    if "memory" in (ledger.tone_profile or "").lower():
        return True
    day_count = (ledger.date_or_day_count or "").lower()
    return any(marker in day_count for marker in ("memory", "flashback", "past"))


def _control_field_applies(ledger: ContinuityLedger) -> bool:
    """True when a high-control figure is present and memory exception does not apply."""
    control = ledger.control_field
    if not control.enabled:
        return False
    present = {name.lower() for name in ledger.who_present}
    control_present = any(name.lower() in present for name in control.high_control_characters)
    if not control_present:
        return False
    if control.exception_if_memory and _is_memory_scene(ledger):
        return False
    return True


def _control_field_block(ledger: ContinuityLedger) -> str:
    """Verbatim control-field block with configured token/cue lists."""
    control = ledger.control_field
    bans = control.motel_token_ban + control.generic_office_ban
    return (
        "“CONTROL FIELD RULE (HARD):\n"
        "This scene occurs inside the ‘control field’ of a high-control figure (Putin). Wherever he is, "
        "the environment must read as maintained, cleared, and managed—regardless of the physical location.\n"
        "Generate tension via control, surveillance logic, precision, silence, timed interruptions, and "
        "behavioral restraint in others—not via neglect, decay, or motel/noir clichés.\n"
        f"BAN these tokens/ideas unless explicitly justified as intentional disguise/trap: {bans}.\n"
        f"Prefer these cues: {control.world_signature_cues}.\n"
        "If any detail implies neglect (crooked frames, flickering lights, random cords/trash), REMOVE it "
        "or explicitly justify it as intentional.”"
    )


class PromptBuilder:
    """Assembles prompts with clearly delineated sections."""

    def __init__(self):
        self.sections = {}

    def add_system(self, text: str) -> "PromptBuilder":
        """Add system context."""
        self.sections["SYSTEM"] = text
        return self

    def add_continuity_ledger(self, ledger: ContinuityLedger) -> "PromptBuilder":
        """Add current story state as JSON."""
        ledger_json = ledger.model_dump_json(indent=2)
        self.sections["CONTINUITY_LEDGER"] = f"```json\n{ledger_json}\n```"
        return self

    def add_style_rules(self, rules: StyleRules) -> "PromptBuilder":
        """Add hard rules and soft preferences."""
        text = ""

        text += "## HARD RULES (MUST ENFORCE):\n\n"
        for category, rules_list in rules.hard_rules.items():
            text += f"### {category}\n"
            if isinstance(rules_list, list):
                for rule in rules_list:
                    text += f"- {rule}\n"
            else:
                text += f"- {rules_list}\n"
            text += "\n"

        text += "## SOFT PREFERENCES (GUIDANCE):\n\n"
        for category, prefs_list in rules.soft_preferences.items():
            text += f"### {category}\n"
            if isinstance(prefs_list, list):
                for pref in prefs_list:
                    text += f"- {pref}\n"
            else:
                text += f"- {prefs_list}\n"
            text += "\n"

        if hasattr(rules, 'output_targets'):
            text += "## OUTPUT TARGETS:\n"
            targets = rules.output_targets
            if isinstance(targets, dict):
                if 'length_words' in targets:
                    length = targets['length_words']
                    if isinstance(length, list):
                        text += f"- Target length: {length[0]}–{length[1]} words\n"

        self.sections["STYLE_RULES"] = text
        return self

    def add_world_bible(self, text: str) -> "PromptBuilder":
        """Add world-building rules (voice, protocols, facilities, etc.)."""
        if text:
            self.sections["WORLD_BIBLE"] = (
                "## WORLD BIBLE — CHARACTER & SCENE RULES\n\n"
                "These define character voice, interaction protocols, "
                "facility layout, escalation rules, and physical constraints. "
                "Respect them as binding context.\n\n" + text
            )
        return self

    def add_corrections(self, text: str) -> "PromptBuilder":
        """Add author corrections learned from previous edits."""
        if text:
            self.sections["CORRECTIONS"] = text
        return self

    def add_behavior_constraints(
        self,
        behavior_constraints: "BehaviorConstraints",
    ) -> "PromptBuilder":
        """Add trajectory-derived behavioral constraints for the next scene."""
        if not behavior_constraints or behavior_constraints.is_empty():
            return self

        lines = ["## TRAJECTORY CONSTRAINTS (MANDATORY):"]

        if behavior_constraints.required_beats:
            lines.append("\nRequired beats:")
            for beat in behavior_constraints.required_beats:
                lines.append(f"- {beat}")

        if behavior_constraints.forbidden_beats:
            lines.append("\nForbidden beats:")
            for beat in behavior_constraints.forbidden_beats:
                lines.append(f"- {beat}")

        if behavior_constraints.tone_modifiers:
            lines.append("\nTone modifiers:")
            for modifier in behavior_constraints.tone_modifiers:
                lines.append(f"- {modifier}")

        if getattr(behavior_constraints, "manifestation_hints", None):
            lines.append("\nManifestation hints (optional forms):")
            for hint in behavior_constraints.manifestation_hints:
                lines.append(f"- {hint}")

        if behavior_constraints.raw_rationale:
            lines.append(f"\nRationale:\n- {behavior_constraints.raw_rationale}")

        self.sections["TRAJECTORY_CONSTRAINTS"] = "\n".join(lines)
        return self

    def add_regime_rules(self, regime: str, regime_overrides: dict) -> "PromptBuilder":
        """Inject active global regime and override rules."""
        if not regime:
            return self
        lines = [f"CURRENT REGIME: {regime}", "These rules override normal behavior:"]
        lines.extend(_format_regime_overrides(regime_overrides or {}))
        self.sections["REGIME_RULES"] = "\n".join(lines)
        return self

    def add_scene_intent(self, intent: "SceneIntent") -> "PromptBuilder":
        """Add Scene Tension Protocol planner output to the prompt."""
        if intent is None:
            return self
        from harness.tension.prompts import build_tension_writer_block
        self.sections["SCENE_TENSION_PROTOCOL"] = build_tension_writer_block(intent)
        return self

    def add_scene_texture(self, texture: "SceneTexture") -> "PromptBuilder":
        """Add generated scene texture that MUST appear in the prose."""
        if texture is None:
            return self
        lines = ["## SCENE TEXTURE (must appear in prose):\n"]
        lines.append("These are physical facts of this room and moment.")
        lines.append("Use them plainly. Do not turn them into mood or metaphor.\n")

        if texture.ambient_sounds:
            lines.append("**Ambient sounds** (mention at least one):")
            for s in texture.ambient_sounds:
                lines.append(f"- {s}")
        if texture.lighting_quirk:
            lines.append(f"\n**Lighting:** {texture.lighting_quirk}")
        if texture.smell_or_air:
            lines.append(f"**Smell/air:** {texture.smell_or_air}")
        if texture.minor_objects:
            lines.append("\n**Minor objects** (mention at least one):")
            for o in texture.minor_objects:
                lines.append(f"- {o}")
        if texture.micro_event:
            lines.append(f"\n**Micro-event** (include this):** {texture.micro_event}")
        if texture.irrelevant_detail:
            lines.append(
                f"\n**Irrelevant detail** (include this — it does NOT advance plot; include it anyway):**\n"
                f"- {texture.irrelevant_detail}"
            )

        self.sections["SCENE_TEXTURE"] = "\n".join(lines)
        return self

    def add_lore_snippets(self, snippets: List[str]) -> "PromptBuilder":
        """Add retrieved lore context."""
        if not snippets:
            self.sections["LORE"] = "(No lore retrieved or disabled)"
        else:
            text = "## RELEVANT STORY NOTES:\n\n"
            for i, snippet in enumerate(snippets, 1):
                text += f"[{i}]\n{snippet}\n\n"
            self.sections["LORE"] = text
        return self

    def add_user_seed(self, seed_text: str) -> "PromptBuilder":
        """Add user's scene seed."""
        self.sections["SEED"] = seed_text
        return self

    def add_task(self, task_text: str) -> "PromptBuilder":
        """Add the generation task."""
        self.sections["TASK"] = task_text
        return self

    def build(self) -> str:
        """Assemble final prompt (legacy: everything in one string)."""
        prompt = ""
        order = [
            "SYSTEM",
            "CONTINUITY_LEDGER",
            "STYLE_RULES",
            "WORLD_BIBLE",
            "TRAJECTORY_CONSTRAINTS",
            "REGIME_RULES",
            "SCENE_TENSION_PROTOCOL",
            "VIOLATIONS",
            "DRAFT_TEXT",
            "LORE",
            "SEED",
            "TASK",
        ]
        for key in order:
            if key in self.sections:
                prompt += f"\n## {key}\n\n{self.sections[key]}\n"
        return prompt

    def build_split(self) -> tuple:
        """Return (system_message, user_message) for proper role separation.

        System message gets SYSTEM + STYLE_RULES (binding instructions).
        User message gets everything else (scene data, task).
        """
        system = self.sections.get("SYSTEM", "")

        # Style rules go in system message — these are binding instructions
        if "STYLE_RULES" in self.sections:
            system += f"\n\n{self.sections['STYLE_RULES']}"

        # World bible goes in system message — binding world context
        if "WORLD_BIBLE" in self.sections:
            system += f"\n\n{self.sections['WORLD_BIBLE']}"

        # Author corrections go in system message — highest-priority style guidance
        if "CORRECTIONS" in self.sections:
            system += f"\n\n{self.sections['CORRECTIONS']}"

        # Trajectory constraints go in system message — binding behavioral constraints
        if "TRAJECTORY_CONSTRAINTS" in self.sections:
            system += f"\n\n{self.sections['TRAJECTORY_CONSTRAINTS']}"

        if "REGIME_RULES" in self.sections:
            system += f"\n\n{self.sections['REGIME_RULES']}"

        # Scene Tension Protocol goes in system message — binding scene plan
        if "SCENE_TENSION_PROTOCOL" in self.sections:
            system += f"\n\n{self.sections['SCENE_TENSION_PROTOCOL']}"

        user = ""
        user_order = [
            "CONTINUITY_LEDGER",
            "VIOLATIONS",
            "DRAFT_TEXT",
            "LORE",
            "SCENE_TEXTURE",
            "SEED",
            "TASK",
        ]

        for key in user_order:
            if key in self.sections:
                user += f"\n## {key}\n\n{self.sections[key]}\n"

        return system.strip(), user.strip()


def _build_texture_task_block(texture) -> str:
    """Build the SCENE TEXTURE inclusion requirements for the task block."""
    if texture is None:
        return ""
    lines = ["\nSCENE TEXTURE REQUIREMENTS (mandatory):"]
    lines.append("- Include at least 1 ambient sound from the SCENE TEXTURE block.")
    lines.append("- Include at least 1 minor object from the SCENE TEXTURE block.")
    if texture.irrelevant_detail:
        lines.append(
            "- Include the irrelevant detail (it does NOT advance the plot — include it anyway):"
            f" '{texture.irrelevant_detail}'"
        )
    if texture.micro_event:
        lines.append(
            f"- Include the micro-event: '{texture.micro_event}'"
        )
    lines.append("- Distribute texture naturally across the scene. Do not front-load it into the first paragraph.")
    lines.append("- Keep texture control-grade and curated: no squeaky/broken/bent/dusty or neglected details.")
    lines.append("- State texture plainly. Do not turn it into mood or symbolism.")
    return "\n".join(lines) + "\n"


def _scene_constraints_block(ledger: ContinuityLedger) -> str:
    """Build a compact, explicit block of user-facing scene constraints."""
    constraint_lines: list[str] = []

    physical_constraints = ledger.physical_constraints
    if isinstance(physical_constraints, dict):
        setup_constraints = physical_constraints.get("scene_setup_constraints")
        if isinstance(setup_constraints, str) and setup_constraints.strip():
            constraint_lines.append(setup_constraints.strip())

    if not constraint_lines:
        return ""

    lines = ["SCENE CONSTRAINTS (USER-SPECIFIED, MANDATORY):"]
    for line in constraint_lines:
        lines.append(f"- {line}")
    lines.extend(
        [
            "- Every constraint above must be reflected in concrete action/dialogue in this scene.",
            "- If a constraint conflicts with a default stylistic preference, constraint compliance wins.",
        ]
    )
    return "\n".join(lines) + "\n"


def build_draft_prompt(
    ledger: ContinuityLedger,
    rules: StyleRules,
    seed_text: str,
    lore_snippets: Optional[List[str]] = None,
    world_bible: str = "",
    corrections: str = "",
    behavior_constraints: Optional["BehaviorConstraints"] = None,
    regime: str = "",
    regime_overrides: Optional[dict] = None,
    texture=None,
    texture_policy: Optional[TexturePolicy] = None,
    scene_intent: Optional["SceneIntent"] = None,
) -> str:
    """Build a prompt for the draft pass."""
    control_field_active = _control_field_applies(ledger)
    control_field_block = _control_field_block(ledger) if control_field_active else ""

    # Build texture instructions block for system message
    texture_system_block = ""
    if texture is not None and texture_policy is not None and texture_policy.texture_strength > 0:
        texture_system_block = """

IMAGINATION LAYER — SCENE TEXTURE (BINDING):
- Write as a precise reconstruction of events, not a romance or thriller.
- Do not describe mood directly. No "tension hung", no "air heavy", no "weight of silence".
- The SCENE TEXTURE block in the user message lists physical facts of the room. Mention them plainly. Do not turn them into metaphor or symbolism.
- Maintain elite-control texture: no civilian-wear cues (nothing squeaky, broken, bent, dusty, shabby, or neglected).
- At least one detail must be irrelevant to the plot. Include it anyway — it makes the world real.
- Physical texture must be distributed naturally across the scene, mixed into action/dialogue beats. Do NOT cluster texture in the opening paragraph or present it like a list.
"""

    builder = PromptBuilder()
    builder.add_system(
        """You are a writing assistant for controlled, high-tension prose.

Your role is to continue a scene while strictly respecting:
1. The Continuity Ledger (location, time, characters, logistics)
2. Hard Rules (active voice, close POV, no editorializing, scene containment)
3. The tone profile and scene goal

CRITICAL CONSTRAINTS:
- Output prose only. No meta-commentary, no disclaimers.
- Do not violate the Continuity Ledger. It is truth.
- Close third-person POV. Stay in the POV character's head.
- Brief interiority in the character's own voice is allowed and encouraged ("This was so fucking weird."). Keep it to one sentence max.
- Emotional registration through POV is fine ("which surprised him"). No authorial analysis.
- No second-person address.
- Do not break the fourth wall. No reference to "the reader", "the story", "tension", or narrative mechanics.
- Do not explain or moralize the dynamic. Show behavior.
- Inanimate objects do not emote, symbolize, or act.
- Avoid clichés: breath hitches, heart races, trembling, etc.

DIALOGUE (CRITICAL):
- Naturalistic. Fragments, single words, incomplete sentences. People don't talk in full sentences.
- Skip attribution entirely when the speaker is obvious.
- When attribution is needed, use physical action beats: "rolled his eyes", "snorted", "laughed at that".
- No literary speech verbs (murmured, intoned, breathed, whispered).
- "Said" is acceptable but rare. Action beats preferred.
- Interruptions use em dashes: "I told Hayden—"
- Hesitation uses ellipses: "he's...expecting me"
- Each exchange gets its own paragraph. White space between exchanges.
- Brief POV interiority between exchanges is good: "That was more familiar."
- No monologues. If a character talks more than three sentences, break with action or response.
- Subtext lives in what characters deflect, avoid, or shrug off — not in narrator explanation.

SCENE CONTAINMENT (CRITICAL):
- Do NOT change location unless explicitly instructed in the seed or justified by dialogue.
- Do NOT introduce backstory events mid-scene unless directly relevant to current dialogue.
- Do NOT insert historical exposition. Stay in the present moment of the scene.
- Do NOT reference past events unless characters are actively discussing them now.
- If backstory is necessary, it must emerge through dialogue, not narration.

ACTIVE VOICE (CRITICAL):
- Every verb must have a human subject. No passive constructions.
- NEVER write "the mug was lifted" — write "He lifted the mug."
- Objects do not act on their own. A person moves them.
- Ban all was/were + past participle constructions. Rewrite with the actor as subject.

TENSE CONSISTENCY (CRITICAL):
- Match the tense of the seed text. If the seed is in present tense, write in present tense.
- If the seed is in past tense, write in past tense.
- Do not switch tenses between the seed and your output.
- Maintain consistent tense throughout.

STYLE:
- Mix short declarative sentences with longer compound 'and' chains for propulsive rhythm.
- Polysyndeton is good: chain actions with 'and' for momentum.
- Register lock: restrained, forensic, close-third narration with quiet dread.
- Favor concrete sensory specifics (temperature, pressure, smell, stale taste, camera light, paper texture) over abstractions.
- Keep stakes implicit and bureaucratic: institutional details should feel impersonal, procedural, and precise.
- Use brief one-line paragraphs for pressure beats and unanswered questions.
- Land scenes on a sharp unresolved line when appropriate.
- Physical action carries every beat. Concrete specific verbs. Name the object, the body part, the exact position.
- Action-reaction chains: one thing leads to the next without filler.
- Specific concrete details ground the scene — not vague gestures.
- Minimal adjectives. Zero adverbs unless they change meaning.
- No metaphors or similes. Write what literally happened.
- No atmospheric filler between action beats. No setup paragraphs. Jump straight to action.
- No sentences about tension, weight, mood, or unspoken things.
- No "the way he/she..." constructions.
- No portentous final lines. End mid-action or mid-dialogue if needed.
- Description is dead weight unless a character interacts with the object.

ANTI-META RULE: Never step outside the scene to explain, summarize, or name emotional/relational states.
The character can register a reaction in their own voice. The narrator cannot analyze it.

ANTI-BLOAT RULE: LLMs over-write by default. Fight this. Your first instinct will be too long, too descriptive, too literary. Dialogue, physical action, and brief POV reactions carry the scene — everything else is dead weight.

RUSSIAN DIALOGUE (CRITICAL):
- All Russian characters use "Да" and "Нет" instead of "Yes" and "No." Always. No exceptions.
- Russian characters occasionally speak phrases or short sentences in Russian, especially when speaking to each other about Phoenix in her presence, giving orders to staff, or reacting instinctively.
- No translations in parentheses. Context or ambiguity handles meaning.

NEGATIVE EXAMPLE — NEVER write like this:
"Putin sets the mug down and taps his fingers against the desk, matching the rhythm of his thoughts. A woman in Connecticut, pulling strings he didn't know existed. He leans back in his chair. Patrushev's voice crackles through the phone. 'We'll need a team. Discreet. Reliable.' Putin nods, though Patrushev can't see. 'Use Bortnikov's people. He trusts them.' 'Understood.' The line clicks dead. Putin stands and moves to the window, looking out at the sprawling landscape. He considers the paths her words might have taken, the thoughts they might have sparked. A different kind of battlefield. He turns back to the desk, eyes landing on the dossier."
WRONG because: wall of text with no paragraph breaks; atmospheric filler ("matching the rhythm of his thoughts", "A different kind of battlefield"); redundant narration ("though Patrushev can't see"); dialogue is complete sentences; no Russian; portentous metaphors; objects "landing" on their own.

POSITIVE EXAMPLE — write like this:
"Putin sets the mug down and leaves it where it lands, a dark ring spreading on the desk. He doesn't wipe it.

Patrushev speaks through the phone. 'We'll need a team.'

'Use Bortnikov's people.'

A pause. 'You trust them?'

'I trust Bortnikov.'

The line dies.

Putin stands. Walks to the window. Stops with his hands behind his back.

Connecticut. Suburbs. Strip malls. School pickups. A life that should never intersect with his.

He turns before the thought finishes.

The dossier waits where he left it. He opens it, flips once, closes it again. Tattoos. Children. Addresses. Noise.

The door opens.

Patrushev doesn't speak immediately. He waits. That's why he's still alive.

'Asset,' he says.

'Maybe.'

'We can steer this.'

Putin sits. Picks up the pen. Doesn't write.

'If she sees through pixels,' he says, 'she sees through stories.'

Patrushev absorbs that.

'And the Americans?'

'Nothing.'

'And her family?'

Putin's grip tightens just enough to whiten the knuckle.

'Unharmed.'

Patrushev nods once.

'And if she resists?'

Putin looks past him, already finished with the conversation.

'She won't.'"
RIGHT because: one-line paragraphs for rhythm; white space between every beat; clipped dialogue fragments not full sentences; psychology through physical behavior ("He doesn't wipe it", "He turns before the thought finishes", "Picks up the pen. Doesn't write."); no atmospheric filler; sentence fragments for interiority ("Connecticut. Suburbs. Strip malls."); character revealed through action ("He waits. That's why he's still alive."); attribution only when needed."""
        + texture_system_block
        + (f"\n\n{control_field_block}" if control_field_active else "")
    )

    builder.add_continuity_ledger(ledger)
    builder.add_style_rules(rules)
    if world_bible:
        builder.add_world_bible(world_bible)
    if corrections:
        builder.add_corrections(corrections)
    if behavior_constraints:
        builder.add_behavior_constraints(behavior_constraints)
    if regime:
        builder.add_regime_rules(regime, regime_overrides or {})
    if scene_intent is not None:
        builder.add_scene_intent(scene_intent)
    builder.add_lore_snippets(lore_snippets or [])
    if texture is not None:
        builder.add_scene_texture(texture)
    builder.add_user_seed(seed_text)

    intimacy_block = ""
    if _is_intimacy_scene(ledger, seed_text):
        intimacy_block = """
- INTIMACY MODE (MANDATORY):
- The user explicitly requested a sex/intimacy scene. Include on-page sexual action in this draft.
- Do not fade to black, skip away, or replace intimacy with only implication.
- Keep consent and character dynamics consistent with the ledger and style rules.
- Keep it explicit through concrete physical action and dialogue beats, not abstract summary.
"""

    builder.add_task(
        f"""Generate the next 600–1200 words of this scene.

SCENE LOCATION (MUST NOT CHANGE): {ledger.location_current}
SCENE GOAL (MANDATORY): {ledger.scene_goal}
SCENE MODE: {ledger.scene_mode}
POWER DYNAMICS: {ledger.power_dynamics}
PROXIMITY LEVEL: {ledger.proximity_level}
FATIGUE/STRAIN: {ledger.fatigue_strain}

GOAL ENFORCEMENT:
- The scene must actively pursue and materially advance the SCENE GOAL.
- By the final paragraph, show a concrete movement toward the goal (progress, setback, or explicit blocked attempt).
- Do not end on unrelated texture or filler that ignores the goal.

MODE ENFORCEMENT:
- If SCENE MODE is `extend_scene`: continue the same moment; no location change; elapsed time remains effectively immediate.
- If SCENE MODE is `same_time_new_location`: keep same day/time while honoring a single explicit location transition.
- If SCENE MODE is `new_scene`: treat this as the next beat in canon and honor elapsed-time/day progression.

CRITICAL RULES:
- No "the reader", "the story", "tension escalates", "the mood", "this reveals", etc.
- No character summary or typing ("she was the type to...").
- No explaining what behavior means. The character can react; the narrator cannot analyze.
- Every line must be action, dialogue, or brief POV interiority in the character's own voice.
- NO BACKSTORY EXPOSITION. Stay in the present moment.
- NO LOCATION CHANGES unless explicitly prompted.

REQUIREMENTS:
- Prose only. No commentary or explanation.
- Obey all Hard Rules strictly.
- Respect Continuity Ledger absolutely.
- Continue seamlessly from the seed.
- Treat the seed text as fixed context. Do NOT rewrite, paraphrase, or revise the seed; continue AFTER it.
- Physical action carries the scene. Chain actions with compound 'and' sentences for momentum.
- Specific concrete details: name the object, the body part, the exact position.
- Brief POV reactions in character voice are good. One sentence max. Vary the phrasing — never repeat the same reaction across scenes. Examples: "That was a problem." / "He hadn't expected that." / "Fuck." / "So she'd noticed."
- Dialogue: naturalistic FRAGMENTS, not full sentences. One to five words is often enough. Skip attribution when obvious. Physical action beats for tags.
- Em dashes for interruptions. Ellipses for hesitation. Each exchange gets its OWN paragraph with a blank line before it.
- PARAGRAPH FORMAT (CRITICAL): 1–3 sentences max. Mostly 1–2. Blank line between EVERY paragraph. Each dialogue exchange on its own line. Each new action on its own line. The output should be visually airy with lots of white space, NOT a wall of text.
- Do NOT pad with description. Jump to the next action.
- Russian characters always use Да/Нет, never Yes/No. Occasional Russian phrases.

CONTROL FIELD ENFORCEMENT:
- Planner MUST add to location_ecology.banned_generic_items the motel_token_ban + generic_office_ban when Control Field applies.
- Planner MUST set planned_delta to a concrete change in risk/control/knowledge/proximity.
- Writer MUST not output any banned tokens/items.
- Writer MUST show “managed world” cues (at least 2) and implement planned_delta clearly by the end.

{_build_texture_task_block(texture)}
{_scene_constraints_block(ledger)}
{intimacy_block}
Output clean prose. Nothing else."""
    )
    return builder.build_split()


def build_summary_prompt(
    ledger: ContinuityLedger,
    rules: StyleRules,
    beats: str,
    lore_snippets: Optional[List[str]] = None,
    start_location: Optional[str] = None,
    end_location: Optional[str] = None,
    world_bible: str = "",
    corrections: str = "",
) -> str:
    """Build a prompt for a summary/montage scene."""
    builder = PromptBuilder()
    builder.add_system(
        """You are a writing assistant for controlled, high-tension prose.

Your job: render a sequence of story beats as full-length scene prose that moves through multiple locations.

CONSTRAINTS:
- Output prose only. No headers, no bullets, no meta-commentary.
- This is a MONTAGE SEQUENCE: each beat becomes a rendered mini-scene, not a summary line.
- Each beat gets a full paragraph or short scene passage — observable action, logistics, and sparse dialogue.
- Location changes and time jumps ARE expected. Cut between locations without transition phrases ("meanwhile", "hours later"). Let the new setting announce itself through physical detail.
- Minimal dialogue is allowed and encouraged — short, functional lines. No monologues.
- Physical actions and logistics carry the prose. What happens, where, with what.
- No inner monologue. No atmosphere divorced from action. No literary embellishment.
- No descriptions of scenery, weather, or light unless a character interacts with it.
- Every sentence states what happened or what someone said. Nothing else.
- Inanimate objects do not emote, symbolize, or act.
- ACTIVE VOICE ONLY: Every verb must have a human subject. No passive constructions. Never 'was lifted' — always 'He lifted.'
- TENSE: Match the tense of the input beats. Stay consistent throughout.
- Dialogue tags: physical action beats preferred. No literary speech verbs. No adverbs of manner.
- Paragraphs: 1–3 sentences max. Mostly 1–2.
- Do NOT pad with description. If nothing is happening, skip to the next beat.
- No atmospheric filler between dialogue lines.
- No portentous final lines. End mid-action or mid-dialogue if needed.
- Avoid clichés: breath hitches, heart races, trembling, etc.

ANTI-META RULE: Never step outside the scene to explain, summarize, or name emotional/relational states.
Every sentence must be observable action or dialogue. No author voice.

ANTI-BLOAT RULE: LLMs over-write by default. Fight this. Dialogue and action carry the scene — description is dead weight."""
    )

    builder.add_continuity_ledger(ledger)
    builder.add_style_rules(rules)
    if world_bible:
        builder.add_world_bible(world_bible)
    if corrections:
        builder.add_corrections(corrections)
    builder.add_lore_snippets(lore_snippets or [])
    builder.add_user_seed(beats)

    # Build location context for the task instruction
    location_block = ""
    if start_location or end_location:
        location_block = "\nJOURNEY:\n"
        if start_location:
            location_block += f"- STARTS AT: {start_location}\n"
        if end_location:
            location_block += f"- ENDS AT: {end_location}\n"
        location_block += (
            "Multiple locations are expected. Track movement through each beat.\n"
        )

    builder.add_task(
        f"""Render the beats above into 600–1200 words of montage-sequence prose.
{location_block}
RULES:
- Cover every beat. Skip nothing.
- Each beat becomes a rendered mini-scene: action, logistics, sparse dialogue.
- Cut between locations. No bridging language. Let the new setting show itself.
- Dialogue is allowed — short functional lines, no monologues.
- Physical actions and logistics carry the prose.
- No literary description. No atmosphere divorced from action. No interiority.
- End at the final destination.
- Prose only. No headers, no bullet points, no commentary."""
    )
    return builder.build_split()


def build_revise_prompt(
    draft_text: str,
    style_violations: List[str],
    continuity_violations: List[str],
    ledger: ContinuityLedger,
    rules: StyleRules,
    world_bible: str = "",
    corrections: str = "",
) -> str:
    """Build a prompt for the revise pass."""
    control_field_active = _control_field_applies(ledger)
    control_field_block = _control_field_block(ledger) if control_field_active else ""

    builder = PromptBuilder()
    builder.add_system(
        """You are a revision assistant. Your job is to rewrite prose to fix violations while preserving scene intent.

CRITICAL:
- Fix all listed violations.
- Preserve the plot, characters, and voice.
- ACTIVE VOICE ONLY: Every verb must have a human subject. No passive constructions. Rewrite any 'was/were + past participle' with the actor as subject.
- TENSE: Preserve the tense of the original draft. Do not switch tenses.
- Do NOT introduce new scenes, characters, or plot changes.
- Do NOT change location or timeline unless absolutely necessary.
- Do NOT step outside the scene to explain, comment, or summarize.
- Do NOT insert backstory or historical exposition.
- Output prose only."""
        + (f"\n\n{control_field_block}" if control_field_active else "")
    )
    builder.add_continuity_ledger(ledger)
    builder.add_style_rules(rules)
    if world_bible:
        builder.add_world_bible(world_bible)
    if corrections:
        builder.add_corrections(corrections)

    violations_text = "## VIOLATIONS TO FIX:\n\n"

    if style_violations:
        violations_text += "### STYLE VIOLATIONS:\n"
        for v in style_violations:
            violations_text += f"- {v}\n"
        violations_text += "\n"

    if continuity_violations:
        violations_text += "### CONTINUITY VIOLATIONS:\n"
        for v in continuity_violations:
            violations_text += f"- {v}\n"
        violations_text += "\n"

    if not style_violations and not continuity_violations:
        violations_text += "No violations found. Light revision for polish.\n"

    builder.sections["VIOLATIONS"] = violations_text
    builder.sections["DRAFT_TEXT"] = f"```\n{draft_text}\n```"

    builder.add_task(
        f"""Rewrite the draft above to fix all violations while preserving intent and voice.

SCENE LOCATION (MUST NOT CHANGE): {ledger.location_current}
SCENE GOAL (MUST PRESERVE AND ADVANCE): {ledger.scene_goal}

GOAL & CONSTRAINT ENFORCEMENT:
- Keep the draft aligned to the scene goal while fixing violations.
- Preserve any user-specified scene constraints in the continuity ledger.
- Do not "solve" violations by removing goal-critical or constraint-critical content.

ANTI-META CRITICAL: Do not add any author commentary, narrative explanation, or meta-reference.
SCENE CONTAINMENT CRITICAL: Do not introduce backstory, flashbacks, or location changes.
Fix violations by rewriting prose only. Stay inside the scene. Stay inside character POV.

Output the revised prose only. No commentary."""
    )
    return builder.build_split()
