class TaskNotFoundError(Exception):
    """Raised when a task cannot be found in the database."""

    def __init__(self, task_id: str):
        self.task_id = task_id
        super().__init__(f"Task with id '{task_id}' not found")


class TaskAlreadyCompletedError(Exception):
    """Raised when attempting to modify an already completed task."""

    def __init__(self, task_id: str = ""):
        self.task_id = task_id
        super().__init__(f"Task '{task_id}' has already completed and cannot be modified")


class InvalidTaskTypeError(Exception):
    """Raised when an unsupported task type is provided."""

    def __init__(self, task_type: str):
        self.task_type = task_type
        super().__init__(f"Invalid task type: '{task_type}'")


class WorkerUnavailableError(Exception):
    """Raised when no Celery workers are available to process tasks."""

    def __init__(self, message: str = "No workers available to process tasks"):
        super().__init__(message)
