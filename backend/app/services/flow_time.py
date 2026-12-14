"""Packet time to database time, shared by the flow pipeline and the host inventory."""

from datetime import datetime, timedelta, timezone

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def to_datetime(time_us: int) -> datetime:
    return EPOCH + timedelta(microseconds=time_us)
