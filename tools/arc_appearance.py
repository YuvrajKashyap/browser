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


def _frame_channels(theme):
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
            return rgb, candidate
    return -12688804, {}


def frame_color(theme):
    return _frame_channels(theme)[0]


def frame_opacity(theme):
    """A stored RGBA alpha is the opacity of the chosen source pigment."""
    _, channels = _frame_channels(theme)
    alpha = channels.get("alpha")
    if type(alpha) in (int, float) and 0 <= alpha <= 1:
        return round(alpha * 100)
    return None


def frame_intensity(theme):
    """Read the modifier only for the observed Windows single-pigment recipe."""
    style = _field(theme, "background", "single", "_0", "style", "color", "_0",
                   "blendedSingleColor", "_0")
    if not isinstance(style, dict) or style.get("translucencyStyle") != "light":
        return None
    value = _field(style, "modifiers", "intensityFactor")
    if type(value) in (int, float) and 0 <= value <= 1:
        return round(value * 100)
    return None
