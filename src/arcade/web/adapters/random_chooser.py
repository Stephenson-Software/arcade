# @author Daniel McCoy Stephenson
"""Python's random module."""

import random


class RandomChooser(object):
    def choose(self, pool):
        return random.choice(pool)
