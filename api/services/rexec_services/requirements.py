"""
Python requirements for a Rexec server: validating the user's list, the packages every
server installs, and the digest that identifies a set of requirements.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Iterable, List

from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import Specifier

from .exceptions import RexecConfigurationError, RexecValidationError

BASE_REQUIREMENTS_FILE = Path(__file__).parent / "data" / "rexec-server-requirements.txt"


def parse_requirements(requirements: Iterable[str]) -> tuple[str, List[str]]:
    """
    Separate the python version requirement from the rest of the packages.
    Returns a tuple of (python_version, user_requirements_list).
    """
    python_version: str | None = None
    user_requirements: List[str] = []

    for raw_requirement in requirements:
        requirement_str = raw_requirement.strip()
        if not requirement_str:
            continue
        try:
            parsed = Requirement(requirement_str)
        except InvalidRequirement as exc:
            raise RexecValidationError(
                f"Invalid requirement '{requirement_str}': {exc}"
            ) from exc

        if parsed.url:
            raise RexecValidationError(
                f"Direct URL references are not allowed: '{requirement_str}'"
            )

        if parsed.name.lower() == "python":
            try:
                specifier: Specifier = next(iter(parsed.specifier))
            except StopIteration as exc:
                raise RexecValidationError(
                    "Python requirement must pin the version using '=='."
                ) from exc

            if specifier.operator != "==":
                raise RexecValidationError(
                    "Python requirement must use '==' to pin a single version."
                )
            python_version = specifier.version
        else:
            # Store packaging's own canonical rendering, not the raw user text --
            # this is what ends up on disk in the requirements ConfigMap.
            user_requirements.append(str(parsed))

    if not python_version:
        raise RexecValidationError(
            "A pinned Python version (e.g., 'python==3.11') is required."
        )

    return python_version, user_requirements


def requirements_digest(python_version: str, user_requirements: List[str]) -> str:
    """
    SHA-1 of the Python pin and the sorted packages. It labels the server's Deployment,
    so a request with the same requirements can be recognized and skipped.
    """
    components = [f"python=={python_version}", *sorted(user_requirements)]
    return hashlib.sha1(" ".join(components).encode("utf-8")).hexdigest()


def load_base_requirements() -> List[str]:
    """Read the packages every Rexec server installs before the user's own."""
    if not BASE_REQUIREMENTS_FILE.exists():
        raise RexecConfigurationError(
            f"Base requirements file missing: {BASE_REQUIREMENTS_FILE}"
        )

    requirements: List[str] = []
    with BASE_REQUIREMENTS_FILE.open("r", encoding="utf-8") as handle:
        for line in handle:
            requirement = line.strip()
            if requirement and not requirement.startswith("#"):
                requirements.append(requirement)

    return requirements
