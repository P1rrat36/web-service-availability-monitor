class DomainError(Exception):
    """Base class for all domain-level errors."""


class InvalidValueError(DomainError):
    """A domain object was constructed with invalid data."""


class IncidentStateError(DomainError):
    """An incident transition is not allowed in the current state."""


class NotFoundError(DomainError):
    """Requested entity does not exist."""


class IncidentAlreadyOpenError(DomainError):
    """The service already has an open incident."""


class AuthenticationError(DomainError):
    """Credentials or token are missing or invalid."""


class PermissionDeniedError(DomainError):
    """The user is not allowed to perform this action."""


class EmailAlreadyRegisteredError(DomainError):
    """A user with this email already exists."""


class ServiceAlreadyExistsError(DomainError):
    """The owner already has a service with this url."""
