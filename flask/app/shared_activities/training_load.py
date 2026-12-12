"""Pure training load calculations shared by activity readers and analytics."""

def power_tss(normalized_power: float | None, ftp: float | None, moving_s: float | None) -> float | None:
    """Calculate TSS from verified measured normalized power and moving seconds."""
    if normalized_power is None or not ftp or ftp <= 0 or not moving_s or moving_s <= 0:
        return None
    return round(float(moving_s) / 3600 * (float(normalized_power) / float(ftp)) ** 2 * 100, 1)
