"""Problems a person can fix. The API turns each one into a clear answer."""


class DefinitionError(ValueError):
    """Something about a workflow, schedule or setting is not valid. The message says what to fix."""


class NotFound(LookupError):
    """There is no such workflow, run, schedule or key."""


class Conflict(RuntimeError):
    """The request makes sense, but not right now."""
