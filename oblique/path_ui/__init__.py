"""The light path page: a patch as the pictures its modules make, in the browser. ``oblique path`` serves it.

:mod:`~oblique.path_ui.moments` draws moments of a patch on the main thread, which owns the graphics
context. :mod:`~oblique.path_ui.server` answers the browser on other threads and never draws.
``static/`` is the page itself: plain HTML, CSS and JavaScript, with no build step.
"""
