"""The engine. All state lives in the database, so any process can stop at any moment and another can carry on."""
from .access import Access
from .housekeeping import Housekeeping
from .queue import Queue
from .schedules import Schedules


class Engine(Schedules, Queue, Access, Housekeeping):
    """Everything in one place. Each part has its own file:

    workflows     saving workflows and their versions
    runs          starting, watching, cancelling and carrying on
    queue         handing steps to workers
    progress      deciding what happens next, and undoing
    schedules     starting workflows by the clock
    access        keys for the API
    housekeeping  numbers and clearing out
    """
