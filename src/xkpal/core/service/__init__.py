"""Running without a window: in a terminal, or as a service that starts together with the computer.

``turn`` makes sure that only one program looks after a server. ``runner`` is the app without a window. ``deputy`` lets
an open window ask the service to start and end the server, so that the server outlives the window and the person who
is signed in. ``plan`` says what a service needs on this computer, and ``onwindows``, ``onlinux`` and ``onmac`` set it up.
"""
