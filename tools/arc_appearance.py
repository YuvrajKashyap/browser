"""Read the authored Arc frame color for the Windows sidebar."""

def _field(value, *keys):
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


def _packed_color(value):
    if not isinstance(value, dict):
        return None
    channels = [value.get(key) for key in ("red", "green", "blue")]
    if any(type(c) not in (int, float) or not -float("inf") < c < float("inf")
           for c in channels):
        return None
    red, green, blue = (round(255 * max(0, min(1, c))) for c in channels)
    return ((red << 16) | (green << 8) | blue) - (1 << 24)


def frame_color(theme):
    """Prefer the authored surface. Use Arc's palette for mixed or absent fills."""
    fill = _field(theme, "background", "single", "_0", "style", "color", "_0")
    candidates = (
        _field(fill, "blendedSingleColor", "_0", "color"),
        _field(fill, "basicColor", "_0", "color"),
        _field(theme, "primaryColorPalette", "shaded"),
        _field(theme, "primaryColorPalette", "midTone"),
    )
    for candidate in candidates:
        rgb = _packed_color(candidate)
        if rgb is not None:
            return rgb
    return -12688804
