"""Errors whose text is written for the person who used the command."""


class UserError(Exception):
    """Something the user should read, such as "no such binary".

    The error handler shows the message as it is and doesn't log its text.
    """


class ConfigError(Exception):
    """The bot can't start with this configuration."""
