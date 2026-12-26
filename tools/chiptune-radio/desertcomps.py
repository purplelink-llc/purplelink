"""The two compositions of the desert-camp stills, read by blender/desert_camp.py (inside Blender) and desertpack.py (outside it).

Art pixels of the 320x180 picture, and metres for distance. The camera is the snowy traveler's with its horizon lowered to HORIZON, so
that the sky gets half the picture.
"""

HORIZON = 96.0

COMPS = {
    # "leaning": the fire left of centre, the traveller reclined against the flank of the camel, which looks back at the fire
    "a": dict(
        fire=(96.0, 8.6), flame=(98.0, 41.0),
        traveller=dict(pose="recline", col=184.0, d=8.45, facing=-1, size=1.22),
        camel=dict(col=232.0, d=9.15, facing=1, head=-1, size=1.0),
        wall=[(-40, 200), (-40, -20), (10, -6), (24, 22), (38, 30), (44, 70), (58, 84), (62, 104), (66, 200)],
        mesa=[(84, 97), (100, 92), (108, 76), (114, 66), (158, 64), (164, 72), (176, 74), (184, 90), (204, 97)],
        milky=(70.0, 80.0, 300.0, -16.0),                 # from (col, row) to (col, row)
    ),
    # "tea": the fire in the middle, the traveller cross-legged on a rug under the lit wall, the camel facing the fire from the right
    "b": dict(
        fire=(150.0, 8.7), flame=(94.0, 39.0),
        traveller=dict(pose="cross", col=72.0, d=8.3, facing=1, size=1.34),
        camel=dict(col=272.0, d=9.0, facing=-1, head=1, size=0.98),
        wall=[(-40, 200), (-40, -20), (26, -8), (40, 14), (70, 20), (80, 48), (102, 62), (108, 92), (118, 200)],
        mesa=[(120, 97), (146, 90), (156, 72), (164, 68), (226, 70), (232, 80), (248, 82), (262, 92), (300, 97)],
        milky=(120.0, -20.0, 330.0, 76.0),
    ),
}
