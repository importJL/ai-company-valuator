"""VALOR backend package.

Layering rules (enforced by review and by ``tests/test_layering.py``)::

    api -> ensemble -> engines -> data

* ``engines`` must not import ``api`` or ``ensemble``.
* ``data`` must not import ``engines``.
* only ``api`` layer speaks HTTP request/response objects.
* only ``ensemble`` may call :func:`app.engines.bridge.to_equity`.
"""

__version__ = "0.1.0"
