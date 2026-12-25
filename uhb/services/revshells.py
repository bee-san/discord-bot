"""Search the reverse shells of data/revshells.py."""

from difflib import get_close_matches

from data.revshells import shells
from uhb.errors import UserError

# "PowerShell #3 (Base64)" has no command of its own: it would have to be built
# from "PowerShell #3" once the address and port are known.
COMMANDS: dict[str, str] = {
    shell["name"]: shell["command"] for shell in shells if "command" in shell
}
_NAMES = {name.lower(): name for name in COMMANDS}
MAX_RESULTS = 3


def find_shells(query: str) -> list[tuple[str, str]]:
    """Return (name, command) pairs, best match first."""
    query = query.strip().lower()
    if query in _NAMES:
        names = [query]
    else:
        names = [name for name in _NAMES if query and query in name]
        names += [
            name
            for name in get_close_matches(query, _NAMES, n=MAX_RESULTS)
            if name not in names
        ]
    if not names:
        raise UserError(
            "I know no reverse shell with a name like this. "
            "Try bash, python or powershell."
        )
    return [(_NAMES[name], COMMANDS[_NAMES[name]]) for name in names[:MAX_RESULTS]]
