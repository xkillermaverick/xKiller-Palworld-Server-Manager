"""What the protection watch looks at. It tells and never acts, so a wrong guess costs nothing but a look.

``gates`` counts who connects to the control ports, ``packets`` counts what arrives for the game, ``programs`` keeps the
fingerprints of the server's program files, and ``openings`` lists settings that let strangers in.

What a real server does was tried out in ``tools/real_watch.py``: on Linux it writes down each wrong password for the
REST API, on Windows it writes nothing, and for RCON nowhere. Finished connections stay visible for a while on both.
"""
