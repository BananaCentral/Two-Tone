"""Encounter classification for reports."""

def encounter_tier(kinds: tuple[str, ...]) -> str:
    return "boss" if "bear" in kinds else "elite" if (
        "tiger" in kinds or "unicorn" in kinds) else "grunt"
