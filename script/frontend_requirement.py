"""Print the home-assistant-frontend requirement of the installed Home Assistant.

The frontend package is a requirement of the frontend integration, not of the
homeassistant package, so installing Home Assistant does not install it. The
tests of the queue card load the real frontend integration and need the
version that the installed Home Assistant release requires:

    uv pip install "$(python script/frontend_requirement.py)"
"""

import importlib.resources
import json

MANIFEST = (
    importlib.resources.files("homeassistant")
    / "components"
    / "frontend"
    / "manifest.json"
)


def main() -> None:
    """Print the requirement, such as home-assistant-frontend==20261125.5."""
    requirements: list[str] = json.loads(MANIFEST.read_text())["requirements"]
    print(
        next(req for req in requirements if req.startswith("home-assistant-frontend=="))
    )


if __name__ == "__main__":
    main()
