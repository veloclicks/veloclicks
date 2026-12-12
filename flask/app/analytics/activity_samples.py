"""Align Strava streams and account for the elapsed seconds they cover."""

from math import ceil

import pandas as pd


def aligned_samples(streams: dict, columns: dict[str, str], *, measured: bool) -> pd.DataFrame:
    """Align values by original sample index before sorting and deduplicating timestamps."""
    times = streams.get('time', {}).get('data') or []
    frame = pd.DataFrame({
        column: pd.Series(
            (streams.get(key, {}).get('data') or []) if key != 'watts' or measured else [],
            dtype='object',
        ).reindex(range(len(times)))
        for column, key in columns.items()
    }, index=range(len(times)))
    seconds = pd.to_numeric(pd.Series(times, index=frame.index), errors='coerce')
    valid = seconds.ge(0) & seconds.lt(2**63) & seconds.mod(1).eq(0)
    frame = frame.loc[valid].assign(elapsed_s=seconds.loc[valid].astype('int64'))
    frame = frame.dropna(subset=['elapsed_s']).drop_duplicates('elapsed_s', keep='last')
    frame = frame.set_index('elapsed_s').sort_index()
    for column, key in columns.items():
        if key == 'moving':
            continue
        values = pd.to_numeric(frame[column], errors='coerce')
        valid = values.abs().lt(float('inf'))
        if key == 'watts':
            valid &= values.ge(0)
        elif key == 'heartrate':
            valid &= values.gt(0)
        frame[column] = values.where(valid)
    return frame


def elapsed_samples(frame: pd.DataFrame, elapsed_s: int | None = None, *,
                    start: int = 0, end: int | None = None) -> pd.DataFrame:
    """Hold each sample until the next timestamp, capped at the median recording step.

    The last timestamp is an exclusive endpoint. Missing samples and elapsed gaps
    remain missing, including time before the first and after the last sample.
    Strava time streams use integer elapsed seconds.
    """
    if frame.empty:
        return frame
    timestamps = frame.index
    terminal = min(timestamps[-1], elapsed_s) if elapsed_s else timestamps[-1]
    lower = max(start, timestamps[0])
    upper = min(end, terminal) if end is not None else terminal
    seconds = pd.RangeIndex(lower, max(lower, upper), name='elapsed_s')
    cadence = ceil(timestamps.to_series().diff().median()) if len(frame) > 1 else 0
    source = timestamps.to_series().reindex(seconds, method='ffill')
    covered = seconds.to_series() - source < cadence
    return frame.reindex(seconds, method='ffill').where(covered, axis=0)


def rolling_power_30s(power: pd.Series) -> pd.Series:
    """Return trailing 30-second means where every second has measured power."""
    return power.rolling(30).mean()
