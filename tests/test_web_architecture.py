# @author Daniel McCoy Stephenson
"""Architecture tests for arcade.web: the areas reach the outside through the
Arcade they are given, and one file holds each port, adapter and area."""

import pathlib

import pytest

from test_hosting_architecture import classes, imports

WEB = pathlib.Path(__file__).resolve().parent.parent / "src" / "arcade" / "web"
AREAS = [p for p in sorted(WEB.glob("*.py")) if p.name not in ("__init__.py", "exchange.py")]
PORTS = [p for p in sorted((WEB / "ports").glob("*.py")) if p.name != "__init__.py"]
ADAPTERS = [p for p in sorted((WEB / "adapters").glob("*.py")) if p.name != "__init__.py"]
# What an area must ask a port for, or leave to the Exchange.
FORBIDDEN = (
    "arcade.web.adapters",
    "arcade.server",
    "arcade.remote",
    "arcade.store",
    "datetime",
    "os",
    "random",
    "sys",
    "time",
    "urllib.request",
)


def violations(source):
    return sorted({n for n in imports(source) if any(n == f or n.startswith(f + ".") for f in FORBIDDEN)})


@pytest.mark.parametrize("path", AREAS + PORTS, ids=lambda p: p.relative_to(WEB).as_posix())
def test_areas_and_ports_never_reach_outside_themselves(path):
    assert violations(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("path", AREAS + PORTS + ADAPTERS, ids=lambda p: p.relative_to(WEB).as_posix())
def test_one_class_per_file(path):
    assert len(classes(path.read_text(encoding="utf-8"))) == 1


def test_only_the_exchange_names_the_cross_origin_headers():
    named = [p.name for p in WEB.rglob("*.py") if '"Cross-Origin-' in p.read_text(encoding="utf-8")]
    assert named == ["exchange.py"]


def test_the_checks_can_fail():
    assert violations("import random\nimport os.path\nfrom arcade.web.adapters import SystemClock\n") == [
        "arcade.web.adapters",
        "arcade.web.adapters.SystemClock",
        "os.path",
        "random",
    ]
    assert violations("import json\nfrom arcade import hall, osmosis\n") == []
