# @author Daniel McCoy Stephenson
"""The machine's clock."""

import datetime


class SystemClock(object):
    def utcNow(self):
        return datetime.datetime.now(datetime.timezone.utc)
