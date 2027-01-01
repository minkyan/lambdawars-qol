# lw_cursors.py - own mouse cursors for attack move, patrol and take cover instead of the wrench.
# The defend cursor is set in lw_defend.py. Images are resource/arrows/lw_*_cursor.cur.
# Python 3.4; all names local (autorun scripts share one global namespace). Delete this file to undo.
def _lw_cursors():
    if not isclient:
        return

    import os
    import importlib
    import traceback

    for module, classname, cursor in (('core.abilities.attackmove', 'AbilityAttackMove', 'attackmove'),
                                      ('core.abilities.patrol', 'AbilityPatrol', 'patrol'),
                                      ('lwcover.ability', 'AbilityLWCover', 'cover')):
        try:
            ability = getattr(importlib.import_module(module), classname)
            ability.cursoricon = 'resource/arrows/lw_%s_cursor.cur' % cursor
        except Exception:
            with open(os.path.join(os.getcwd(), 'lw_cursors.log'), 'a') as f:
                f.write(traceback.format_exc())


_lw_cursors()
