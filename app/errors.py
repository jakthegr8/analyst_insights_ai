"""The error that ends a request. `app/api/errors.py` makes the reply of it."""

from collections.abc import Mapping, Sequence

from app.models.api import ErrorCode


class ApiError(Exception):
    """Ends a request with an error reply."""

    def __init__(
        self,
        status: int,
        code: ErrorCode,
        *,
        headers: Mapping[str, str] | None = None,
        inputs: Sequence[str] | None = None,
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code: ErrorCode = code
        self.headers = headers
        self.inputs = inputs  # of `inputs_wait`: the inputs of the model that wait
