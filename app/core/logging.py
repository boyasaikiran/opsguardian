"""
Structured logging.

Why JSON logs instead of plain text (this WILL come up in interviews):
- Plain text logs are for humans reading a terminal.
- JSON logs are for machines: they get shipped to Loki/ELK/CloudWatch and
  queried like data ("show me all logs where status_code=500 AND
  path=/payments in the last 10 minutes"). You can't do that reliably with
  free-text log lines.
- Including `request_id` on every log line is what lets you correlate a
  single user request across multiple log statements, and later across
  a metric spike -> a specific failing request -> root cause. This
  correlation is the core skill this whole project is meant to prove.
"""
import logging
import json
import sys
from contextvars import ContextVar

# ContextVar = a per-request "global" that's safe under async concurrency.
# Regular globals would leak request_id between concurrent requests.
request_id_ctx_var: ContextVar[str] = ContextVar("request_id", default="-")


class JSONFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_ctx_var.get(),
        }
        # Allow callers to attach extra structured fields, e.g.
        # logger.info("order_created", extra={"order_id": "..."})
        for key, value in record.__dict__.items():
            if key.startswith("_extra_"):
                payload[key.replace("_extra_", "")] = value
        return json.dumps(payload)


def configure_logging(log_level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JSONFormatter())

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(log_level)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
