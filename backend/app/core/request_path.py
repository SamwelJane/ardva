"""The request being served, for the record of a refused access."""

from contextvars import ContextVar

REQUEST_PATH: ContextVar[str] = ContextVar("request_path", default="")
