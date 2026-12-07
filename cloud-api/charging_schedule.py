"""A short description of a daily charging schedule, for the resident portal."""


def _clock(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def _limit_text(limit_kw: float) -> str:
    if limit_kw == 0:
        return "no charging"
    number = int(limit_kw) if float(limit_kw).is_integer() else limit_kw
    return f"{number} kW"


def summarize_sunshine(periods) -> str:
    """The sunshine profile: its one period is the power in full sun. Weaker sun charges less, no sun charges nothing."""
    limits = [limit for _, limit in periods]
    power = _limit_text(max(limits)) if limits else "Full power"
    return f"up to {power}, following the strength of the sun"


def summarize_periods(periods) -> str:
    """What a resident should read about the schedule.

    `periods` are (start_minute, limit_kw): the limit that applies from that minute after local
    midnight until the next period. One limit from midnight is the whole day.
    """
    ordered = sorted((start, limit) for start, limit in periods)
    if not ordered:
        return "No limit"
    if len(ordered) == 1 and ordered[0][0] == 0:
        return _limit_text(ordered[0][1])

    pauses = []
    charging_limits = []
    for index, (start, limit) in enumerate(ordered):
        end = ordered[(index + 1) % len(ordered)][0]
        if limit == 0:
            end_text = "24:00" if end == 0 else _clock(end)
            pauses.append(f"{_clock(start)} and {end_text}")
        else:
            charging_limits.append(limit)

    if pauses and charging_limits and len(set(charging_limits)) == 1:
        return f"{_limit_text(charging_limits[0])}, no charging between {pauses[0]}"
    return ", ".join(f"{_clock(start)} {_limit_text(limit)}" for start, limit in ordered)
