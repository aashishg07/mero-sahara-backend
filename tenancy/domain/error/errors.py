from common.exceptions import AlreadyExistsException, ObjectNotFoundException


class OrganizationNotFoundException(ObjectNotFoundException):
    message = "Organization not found"


class ProjectNotFoundException(ObjectNotFoundException):
    message = "Project not found"


class TaskNotFoundException(ObjectNotFoundException):
    message = "Task not found"


class OrganizationRoleAlreadyExistsException(AlreadyExistsException):
    message = "Role is already available to this organization"
