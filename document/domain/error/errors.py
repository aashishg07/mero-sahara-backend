from common.exceptions import (
    AlreadyExistsException,
    ObjectNotFoundException,
    PayloadTooLargeException,
    ValidationException,
)


class DocumentDataNotFoundException(ObjectNotFoundException):
    message = "Document not found"


class DocumentDataAlreadyExistsException(AlreadyExistsException):
    message = "Document already exists"


class FileDataNotFoundException(ObjectNotFoundException):
    message = "File not found"


class FileTooLargeException(PayloadTooLargeException):
    """413, not 400.

    A client can retry an oversize upload with a smaller file; it cannot retry
    a rejected MIME type. Distinguishing the two without string-matching the
    message is worth the status code. This used to inherit ValidationException
    and answer 400.
    """

    message = "File exceeds size limit"


class InvalidFileTypeException(ValidationException):
    message = "File type not allowed"


class FileNotAttachedException(ObjectNotFoundException):
    message = "File not attached to document"
