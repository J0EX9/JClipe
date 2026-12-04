"""Shared Aspect Ratio presets and platform metadata."""

from dataclasses import dataclass


@dataclass(frozen=True)
class AspectRatioPreset:
    id: str
    label: str
    width: int
    height: int
    platforms: tuple[str, ...]

    @property
    def ratio(self) -> float:
        return self.width / self.height


ASPECT_RATIOS: dict[str, AspectRatioPreset] = {
    "9:16": AspectRatioPreset(
        id="9:16",
        label="9:16 Vertical",
        width=1080,
        height=1920,
        platforms=("YouTube Shorts", "TikTok", "Reels", "Snapchat"),
    ),
    "4:5": AspectRatioPreset(
        id="4:5",
        label="4:5 Portrait",
        width=1080,
        height=1350,
        platforms=("Instagram Feed", "Facebook Feed", "LinkedIn"),
    ),
    "1:1": AspectRatioPreset(
        id="1:1",
        label="1:1 Square",
        width=1080,
        height=1080,
        platforms=("X (Twitter)", "Instagram", "Facebook", "LinkedIn"),
    ),
    "16:9": AspectRatioPreset(
        id="16:9",
        label="16:9 Landscape",
        width=1920,
        height=1080,
        platforms=("YouTube", "X (Twitter)", "Highlights"),
    ),
}


def resolve_aspect_ratio(value: str | None) -> AspectRatioPreset:
    if value and value in ASPECT_RATIOS:
        return ASPECT_RATIOS[value]
    return ASPECT_RATIOS["9:16"]
