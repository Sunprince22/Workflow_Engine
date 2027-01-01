"""Working out the next time in a schedule."""
from datetime import datetime, timezone

import pytest

from workflow_engine import DefinitionError
from workflow_engine.cron import next_after


def at(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp()


@pytest.mark.parametrize("cron, now, expected", [
    ("* * * * *", "2027-01-01 10:00:30", "2027-01-01 10:01"),
    ("* * * * *", "2027-01-01 10:00:00", "2027-01-01 10:01"),
    ("*/15 * * * *", "2027-01-01 10:46", "2027-01-01 11:00"),
    ("0 9 * * 1-5", "2027-01-01 09:00", "2027-01-04 09:00"),
    ("0 9 * * 7", "2027-01-01 09:00", "2027-01-03 09:00"),
    ("30 23 31 * *", "2027-01-31 23:30", "2027-03-31 23:30"),
    ("0 0 29 2 *", "2027-01-01 00:00", "2028-02-29 00:00"),
    ("0 0 29 2 *", "2096-03-01 00:00", "2104-02-29 00:00"),
    ("5,10-12 8 * * *", "2027-01-01 08:05", "2027-01-01 08:10"),
    ("0 0 13 * 5", "2027-01-02 00:00", "2027-01-08 00:00"),
    ("@monthly", "2027-12-31 23:59", "2028-01-01 00:00"),
])
def test_the_next_time(cron, now, expected):
    assert next_after(cron, at(now)) == at(expected)


@pytest.mark.parametrize("bad", ["", "* * * *", "60 * * * *", "* * 0 * *", "5-1 * * * *", "*/0 * * * *", "*/ * * * *", "x * * * *", "-1 * * * *", "0 0 30 2 *"])
def test_broken_times_are_refused(bad):
    with pytest.raises(DefinitionError):
        next_after(bad, at("2027-01-01 00:00"))
