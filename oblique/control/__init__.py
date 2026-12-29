"""Steering a running show from other programs, over a local socket. See ``docs/control-protocol.md``.

* :mod:`~oblique.control.client`: :class:`~oblique.control.client.ControlClient`, for anything that connects.
* :mod:`~oblique.control.server`: :class:`~oblique.control.server.ControlServer`, inside the engine's process.
* :mod:`~oblique.control.sessions`: the files that say which shows are running.
* :mod:`~oblique.control.show`: what ``oblique start`` and ``oblique live`` do around each frame.
* :mod:`~oblique.control.features`: one file per feature that adds methods and work to a show.

``client``, ``protocol`` and ``sessions`` use the standard library and :mod:`oblique.core.errors` only.
"""
