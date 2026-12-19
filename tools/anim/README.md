Animation viewer for ObjCharacterAnim{Male,Female}.dat (decompress the LZMA-alone file first).
`animlib.Anim(data)` decodes skeleton + clips; `fk2` gives world joint positions (convention verified on the run cycle);
`catalog.py out.png 4,5,6` renders stick-figure frames per clip. Needs numpy + matplotlib.
Clips: 4 walk, 5 jog, 6/7 sprint variants, 1-3 idle (custom), 29 = 9-frame arms-out/knee-raise (jump-like), 54/55 get-up.
