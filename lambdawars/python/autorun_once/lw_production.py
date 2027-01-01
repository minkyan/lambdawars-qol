# lw_production.py - easier macro:
#   right click a unit's build button: one more of the selected buildings keeps building that unit; once they all
#   do, further right clicks stop them one at a time
#   lw_repeat_pause: pause or resume all of them
#   lw_select_production: select all your production buildings
#   The selected buildings' cards show what each one builds, how far it is, how many wait, idle and repeating.
# Needs binds "F2" "lw_select_production" and "F4" "lw_repeat_pause". The repeating runs on the server, so it works
# in games you host. Python 3.4; all names local (autorun scripts share one global namespace).
# Delete this file (and the two binds) to undo.
def _lw_production():
    import os
    import time
    import traceback

    def log(text):
        with open(os.path.join(os.getcwd(), 'lw_production.log'), 'a') as f:
            f.write(time.strftime('%H:%M:%S ') + ('client ' if isclient else 'server ') + text + '\n')

    lasterror = {'text': None}

    def logerror():
        text = traceback.format_exc()
        if text != lasterror['text']:  # tick methods would otherwise repeat the same error forever
            lasterror['text'] = text
            log(text)

    def server():
        from srcbuiltins import RegisterTickMethod
        from gameinterface import concommand
        from utils import UTIL_GetCommandClient
        from playermgr import SimulatedPlayer
        from core.units import unitlist, basecombat, unitpopulationcount, GetMaxPopulation
        from core.resources import FindFirstCostSet
        from core.abilities.base import DoAbilitySimulated

        if hasattr(basecombat, '_lw_production_server'):
            return

        repeats = {}  # factory entindex -> (factory, unit name)
        state = {'paused': False}

        def canpay(factory, name, owner):
            info = factory.unitinfo.GetAbilityInfo(name, owner)
            if info.costs and not FindFirstCostSet(info.costs, owner):
                return False
            try:
                used = unitpopulationcount[owner]
            except (KeyError, IndexError):
                used = 0
            return used + info.population <= GetMaxPopulation(owner)

        def think():
            if state['paused']:
                return
            for index, (factory, name) in list(repeats.items()):
                try:
                    if not factory or not factory.IsAlive():
                        del repeats[index]
                        continue
                    # only when idle, so anything queued by hand goes first and little money is tied up
                    if factory.constructionstate != factory.BS_CONSTRUCTED or len(factory.buildqueue):
                        continue
                    owner = factory.GetOwnerNumber()
                    if not canpay(factory, name, owner):
                        continue  # try again later, without a "not enough resources" message
                    player = SimulatedPlayer(owner, selection=[factory.GetHandle()])
                    DoAbilitySimulated(player, name, factory.GetUnitType(), [], True)
                except Exception:
                    logerror()
                    repeats.pop(index, None)

        def cc_repeat(args):
            try:
                player = UTIL_GetCommandClient()
                words = args.ArgS().replace('"', '').split()
                if not player or len(words) != 2:
                    return
                name, indices = words[0], [int(i) for i in words[1].split(',')]
                for factory in list(unitlist[player.GetOwnerNumber()]):
                    index = factory.entindex()
                    if index not in indices or not hasattr(factory, 'buildqueue'):
                        continue
                    if name == '-':
                        repeats.pop(index, None)
                    elif name in factory.abilitiesbyname:
                        repeats[index] = (factory, name)
                log('repeat %s on %s' % (name, indices))
                think()
            except Exception:
                logerror()

        def cc_pause(args):
            state['paused'] = args.ArgS().replace('"', '').strip() == '1'
            log('paused: %s' % state['paused'])

        basecombat._lw_production_server = [
            concommand('lw_repeat', 'Keep building a unit', 0)(cc_repeat),
            concommand('lw_repeat_set_paused', 'Pause repeat building', 0)(cc_pause),
        ]
        basecombat._lw_production_think = think
        RegisterTickMethod(think, 0.5, True)
        log('loaded')

    def client():
        import weakref
        from vgui import surface
        from srcbuiltins import RegisterTickMethod
        from gameinterface import engine, concommand
        from entities import C_HL2WarsPlayer
        from core.units import unitlist, basecombat, UnitInfo
        from core.hud.abilities import BaseHudAbilities, AbilitySectionButton
        from core.hud.buildings import HudBuildQueue
        from core.hud.units import UnitButton

        if hasattr(basecombat, '_lw_production_client'):
            return

        repeats = {}  # factory entindex -> (factory, unit name); what this player switched on
        state = {'paused': False, 'removing': None}

        def isfactory(unit):
            return bool(unit) and hasattr(unit, 'buildtypes') and hasattr(unit, 'buildamount')

        def repeating(factory):
            entry = repeats.get(factory.entindex())
            return entry[1] if entry and entry[0] == factory else None

        def select(player, units):
            player.ClearSelection(False)
            engine.ServerCommand('player_clearselection')
            player.MakeSelection(units)

        # right click on a unit's build button toggles repeat building
        baseoncommand = BaseHudAbilities.OnCommand

        def OnCommand(self, command):
            try:
                words = command.split('_')
                if words[0] == 'abilityslotright':
                    player = C_HL2WarsPlayer.GetLocalHL2WarsPlayer()
                    first, last = player.GetSelectedUnitTypeRange()
                    unit = player.GetUnit(first)
                    abilities = unit.unitinfo.abilities
                    if getattr(player, 'hudabilitiesmap', None):
                        abilities = player.hudabilitiesmap[-1]
                    info = unit.unitinfo.GetAbilityInfo(abilities[int(words[1])], unit.GetOwnerNumber())
                    factories = [u for u in list(player.GetSelection())[first:last]
                                 if isfactory(u) and u.GetOwnerNumber() == player.GetOwnerNumber()]
                    if factories and isinstance(info, type) and issubclass(info, UnitInfo):
                        # one building per click, the same as a left click training one unit
                        off = [f for f in factories if repeating(f) != info.name]
                        group = (info.name, sorted(f.entindex() for f in factories))
                        # once every building has it, clicks count down until none has it
                        if len(off) == len(factories):
                            state['removing'] = None
                        elif not off:
                            state['removing'] = group
                        on = state['removing'] != group
                        if on:  # first a building with no repeat yet, then the one with the least queued
                            factory = min(off, key=lambda f: (bool(repeating(f)), sum(list(f.buildamount))))
                            repeats[factory.entindex()] = (factory, info.name)
                        else:
                            factory = [f for f in factories if repeating(f) == info.name][-1]
                            repeats.pop(factory.entindex(), None)
                        engine.ServerCommand('lw_repeat %s %d' % (info.name if on else '-', factory.entindex()))
                        log('repeat %s: %s, building %d of %d selected' % (info.name, on, factory.entindex(),
                                                                           len(factories)))
                        return
            except Exception:
                logerror()
            return baseoncommand(self, command)

        BaseHudAbilities.OnCommand = OnCommand

        # Clicking a unit in the build queue cancels it. Repeating has to stop with it, otherwise the server queues
        # the same unit again right away and the click only restarts its progress.
        basequeuecommand = HudBuildQueue.OnCommand

        def OnQueueCommand(self, command):
            try:
                words = command.split('_')
                if words[0] == 'queue':
                    player = C_HL2WarsPlayer.GetLocalHL2WarsPlayer()
                    factory = player.GetUnit(0).Get()
                    name = repeating(factory) if factory else None
                    if name and list(factory.buildtypes)[int(words[1])] == name:
                        repeats.pop(factory.entindex(), None)
                        engine.ServerCommand('lw_repeat - %d' % factory.entindex())
                        log('repeat %s off: cancelled in the queue' % name)
            except Exception:
                logerror()
            return basequeuecommand(self, command)

        HudBuildQueue.OnCommand = OnQueueCommand

        # Drawn on what the game already shows: idle, training or repeating on each building's portrait, and the
        # repeat mark on the command card button of the unit being repeated.
        painted = weakref.WeakKeyDictionary()  # portrait -> icon it last drew
        commandcard = weakref.WeakKeyDictionary()  # build button -> icon it last drew

        def entity(unit):
            return unit.Get() if hasattr(unit, 'Get') else unit

        # One small status icon in the top left corner of a card, drawn from materials/vgui/lw/prod_*
        textures = {}  # icon name -> texture id, each loaded once

        def icon(button, kind):
            if kind not in textures:
                textures[kind] = surface().CreateNewTextureID()
                surface().DrawSetTextureFile(textures[kind], 'vgui/lw/prod_%s' % kind, True, False)
            w, h = button.GetSize()
            size = max(14, min(28, int(w * 0.27)))
            edge = int(w * 0.06)
            surface().DrawSetColor(255, 255, 255, 255)
            surface().DrawSetTexture(textures[kind])
            surface().DrawTexturedRect(edge, edge, edge + size, edge + size)

        emptysince = {}  # factory entindex -> when a repeating building's queue was first seen empty
        gap = 2.0  # seconds the repeat icon is held between units, the server queues the next one shortly after

        def status(factory):  # what a building's portrait shows
            queued = sum(list(factory.buildamount))
            index = factory.entindex()
            if queued or state['paused'] or not repeating(factory):
                emptysince.pop(index, None)
            if repeating(factory):
                if state['paused']:
                    return 'paused'
                if queued or time.time() - emptysince.setdefault(index, time.time()) < gap:
                    return 'repeat'
            return 'building' if queued else 'idle'  # idle: also repeating but unable to afford the next unit

        def portraitstatus(button):
            factory = entity(button.unit)
            if isfactory(factory) and factory.constructionstate == factory.BS_CONSTRUCTED:
                return status(factory)
            return None

        def paintcard(button):
            painted[button] = kind = portraitstatus(button)
            if kind:
                icon(button, kind)

        def repeatmark(button):  # the command card button of a unit the selected buildings are repeating
            name = getattr(button.info, 'name', None)
            player = C_HL2WarsPlayer.GetLocalHL2WarsPlayer()
            if name and player and any(isfactory(u) and repeating(u) == name for u in player.GetSelection()):
                return 'paused' if state['paused'] else 'repeat'
            return None

        def paintbutton(button):
            commandcard[button] = kind = repeatmark(button)
            if kind:
                icon(button, kind)

        def addpaint(buttonclass, extra):
            basepaint = buttonclass.Paint

            def Paint(self):
                basepaint(self)
                try:
                    extra(self)
                except Exception:
                    logerror()

            buttonclass.Paint = Paint

        addpaint(UnitButton, paintcard)
        addpaint(AbilitySectionButton, paintbutton)

        def redraw(panel):
            # The game caches drawing on the panels around a card too, so all of them are flushed
            for i in range(6):
                if not panel:
                    return
                flush = getattr(panel, 'FlushSBuffer', None)
                if flush:
                    try:
                        flush()
                    except TypeError:  # plain game panels refuse the call, the ones above may still take it
                        pass
                parent = getattr(panel, 'GetParent', None)
                panel = parent() if parent else None

        def tick():
            try:
                for buttons, current in ((painted, portraitstatus), (commandcard, repeatmark)):
                    for button, drawn in list(buttons.items()):
                        if current(button) != drawn:
                            redraw(button)
            except Exception:
                logerror()

        def cc_select(args):
            try:
                player = C_HL2WarsPlayer.GetLocalHL2WarsPlayer()
                if player:
                    units = [u for u in unitlist[player.GetOwnerNumber()] if isfactory(u) and u.IsAlive()]
                    if units:
                        select(player, units)
            except Exception:
                logerror()

        def cc_pause(args):
            state['paused'] = not state['paused']
            engine.ServerCommand('lw_repeat_set_paused %d' % state['paused'])
            print('Repeat building %s' % ('PAUSED' if state['paused'] else 'resumed'))

        basecombat._lw_production_client = [
            concommand('lw_select_production', 'Select all production buildings', 0)(cc_select),
            concommand('lw_repeat_pause', 'Pause or resume repeat building', 0)(cc_pause),
        ]
        basecombat._lw_production_tick = tick
        RegisterTickMethod(tick, 0.15, True)
        log('loaded')

    try:
        if isserver:
            server()
        if isclient:
            client()
    except Exception:
        logerror()


_lw_production()
