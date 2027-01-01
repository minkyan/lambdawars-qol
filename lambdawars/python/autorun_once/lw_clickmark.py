# lw_clickmark.py - a ring and dot on the ground where a command is clicked, in the command's colour.
# The effects are in particles/lw_click.pcf. Defend (lw_defend.py) and the radial attack move (lw_radial.py)
# call basecombat._lw_clickmark; attack move, patrol and take cover are hooked here.
# Python 3.4; all names local (autorun scripts share one global namespace). Delete this file to undo.
def _lw_clickmark():
    if not isclient:
        return

    import os
    import time
    import importlib
    import traceback
    from particles import CNewParticleEffect, ReadParticleConfigFile, PrecacheParticleSystem
    from core.signals import prelevelinit, prelevelshutdown
    from core.units import basecombat

    if hasattr(basecombat, '_lw_clickmark'):
        return

    shown = []  # (time, effect), kept while it plays

    # Creating an effect that was not preloaded for the level crashes the game, so nothing is drawn until
    # preload() has run for the current level.
    ready = [False]

    def logerror():
        with open(os.path.join(os.getcwd(), 'lw_clickmark.log'), 'a') as f:
            f.write(traceback.format_exc())

    def log(text):
        with open(os.path.join(os.getcwd(), 'lw_clickmark.log'), 'a') as f:
            f.write('%s %s\n' % (time.strftime('%H:%M:%S'), text))

    def clickmark(kind, position):
        if not ready[0]:
            return
        try:
            effect = CNewParticleEffect.Create(None, 'lw_click_%s' % kind)
            effect.SetControlPoint(0, position)
            now = time.time()
            shown[:] = [s for s in shown if now - s[0] < 2.0] + [(now, effect)]
        except Exception:
            logerror()

    def hook(module, classname, kind):
        ability = getattr(importlib.import_module(module), classname)
        basedoability = ability.DoAbility

        def DoAbility(self):
            if not getattr(self, 'autocasted', False):
                position = getattr(self, 'targetpos', None)
                if position is not None:
                    clickmark(kind, position)
            basedoability(self)

        ability.DoAbility = DoAbility

    def preload(**kwargs):
        ready[0] = False
        try:
            for kind in ('attackmove', 'defend', 'cover', 'patrol'):
                PrecacheParticleSystem('lw_click_%s' % kind)
                PrecacheParticleSystem('lw_click_%s_dot' % kind)
            ready[0] = True
            log('effects preloaded for this level')
        except Exception:
            logerror()

    def unload(**kwargs):
        ready[0] = False

    try:
        ReadParticleConfigFile('particles/lw_click.pcf')
        prelevelinit.connect(preload, weak=False)
        prelevelshutdown.connect(unload, weak=False)
        basecombat._lw_clickmark = clickmark
        log('loaded')
    except Exception:
        logerror()
        return

    for module, classname, kind in (('core.abilities.attackmove', 'AbilityAttackMove', 'attackmove'),
                                    ('core.abilities.patrol', 'AbilityPatrol', 'patrol'),
                                    ('lwcover.ability', 'AbilityLWCover', 'cover')):
        try:
            hook(module, classname, kind)
        except Exception:
            logerror()


_lw_clickmark()
