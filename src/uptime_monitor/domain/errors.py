class DomainError(Exception):
    """Base class for all domain-level errors."""


class InvalidValueError(DomainError):
    """A domain object was constructed with invalid data."""


class IncidentStateError(DomainError):
    """An incident transition is not allowed in the current state."""
