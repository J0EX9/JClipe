"""Shared Video / Content Type (Genre) presets and editorial rules."""

from dataclasses import dataclass


@dataclass(frozen=True)
class GenrePreset:
    id: str
    label: str
    description: str
    min_duration: int
    max_duration: int
    default_caption_preset: str
    default_headline_mode: str  # hook | full | hidden
    default_layout_mode: str    # auto | face_track | split_gaming | split_dual | center_crop
    mg_density: str             # low | medium | high
    moment_prompt_focus: str


GENRE_PRESETS: dict[str, GenrePreset] = {
    "podcast": GenrePreset(
        id="podcast",
        label="Podcast / Interview",
        description="Bold opinions, debates, emotional stories & punchy takeaways",
        min_duration=25,
        max_duration=65,
        default_caption_preset="viral-neon-italic",
        default_headline_mode="full",
        default_layout_mode="face_track",
        mg_density="medium",
        moment_prompt_focus="Prioritize bold opinions, heated debates, counter-intuitive insights, emotional or relatable stories, and punchy takeaways.",
    ),
    "gaming": GenrePreset(
        id="gaming",
        label="Gaming / Stream",
        description="High-energy clutches, funny fails, hype reactions & banter",
        min_duration=15,
        max_duration=40,
        default_caption_preset="beast-mode",
        default_headline_mode="hook",
        default_layout_mode="split_gaming",
        mg_density="low",
        moment_prompt_focus="Prioritize high-energy moments, clutches, funny fails, hype reactions, rage/surprise peaks, and punchy squad banter.",
    ),
    "talking_head": GenrePreset(
        id="talking_head",
        label="Talking Head / Educational",
        description="Strong hooks, actionable steps, stats & clear insights",
        min_duration=20,
        max_duration=55,
        default_caption_preset="hormozi-bold",
        default_headline_mode="hook",
        default_layout_mode="face_track",
        mg_density="high",
        moment_prompt_focus="Prioritize strong curiosity hooks, actionable frameworks, surprising statistics, and clear step-by-step educational payoffs.",
    ),
    "reaction": GenrePreset(
        id="reaction",
        label="Reaction / Commentary",
        description="Sharp commentary, shocked reactions & comedic timing",
        min_duration=15,
        max_duration=45,
        default_caption_preset="duo-tone-pop",
        default_headline_mode="hook",
        default_layout_mode="face_track",
        mg_density="medium",
        moment_prompt_focus="Prioritize sharp commentary, shocked or expressive reactions, comedic timing, and strong opinionated punchlines.",
    ),
    "vlog": GenrePreset(
        id="vlog",
        label="Vlog / General",
        description="Storytelling beats, surprising moments & visual transitions",
        min_duration=18,
        max_duration=50,
        default_caption_preset="creator-orange",
        default_headline_mode="hook",
        default_layout_mode="auto",
        mg_density="low",
        moment_prompt_focus="Prioritize engaging storytelling beats, unexpected twists, relatable daily moments, and clean narrative payoffs.",
    ),
}


def resolve_genre(value: str | None) -> GenrePreset:
    if value and value in GENRE_PRESETS:
        return GENRE_PRESETS[value]
    return GENRE_PRESETS["podcast"]
