"""Command-line tools: accounts, loader, review, list check, records.

Each tool calls `app.log.configure()` first and writes a `start` line. Its log lines go to
standard error; standard output holds only the result of the tool.
"""
