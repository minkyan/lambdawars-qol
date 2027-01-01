# lw_idlebuilder.py - lw_idle_builder selects your next idle builder and moves the camera to it.
# Needs the bind "g" "lw_idle_builder". The server decides who is idle (it knows every unit's orders), so it
# works in games you host. Python 3.4; all names local. Delete this file (and the bind) to undo.
def _lw_idlebuilder():
    import os
    import time
    import traceback

    def logerror():
        with open(os.path.join(os.getcwd(), 'lw_idlebuilder.log'), 'a') as f:
            f.write(time.strftime('%H:%M:%S ') + traceback.format_exc() + '\n')

    workers = ('unit_combine_citizen', 'unit_rebel_engineer', 'unit_stalker', 'unit_xen_slave')

    try:
        from core.usermessages import usermessage, CReliableSingleUserRecipientFilter
        from core.units import unitlist, basecombat

        # sent by the server, run on the asking player's client
        @usermessage('lw_idle_builder_found')
        def found(index, *args, **kwargs):
            try:
                from entities import C_HL2WarsPlayer
                from gameinterface import engine
                player = C_HL2WarsPlayer.GetLocalHL2WarsPlayer()
                for unit in unitlist[player.GetOwnerNumber()]:
                    if unit.entindex() == index and unit.IsAlive():
                        player.ClearSelection(False)
                        engine.ServerCommand('player_clearselection')
                        player.MakeSelection([unit])
                        if hasattr(player, 'SnapCameraTo'):
                            player.SnapCameraTo(unit.GetAbsOrigin())
                        return
                print('No idle builder')
            except Exception:
                logerror()

        if isserver and not hasattr(basecombat, '_lw_cc_idle_builder'):
            from gameinterface import concommand
            from utils import UTIL_GetCommandClient

            last = {}  # owner number -> entindex given last time, to step through them

            def idle(unit):
                return (unit.IsAlive() and unit.unitinfo.name in workers and not unit.orders
                        and not getattr(unit, 'activeability', None) and not getattr(unit, 'garrisoned', False))

            def cc_idle_builder(args):
                try:
                    player = UTIL_GetCommandClient()
                    if not player:
                        return
                    owner = player.GetOwnerNumber()
                    indices = sorted(u.entindex() for u in list(unitlist[owner]) if idle(u))
                    after = [i for i in indices if i > last.get(owner, -1)]
                    index = (after or indices or [-1])[0]
                    last[owner] = index
                    found(index, filter=CReliableSingleUserRecipientFilter(player))
                except Exception:
                    logerror()

            basecombat._lw_cc_idle_builder = concommand('lw_idle_builder', 'Select the next idle builder',
                                                        0)(cc_idle_builder)
    except Exception:
        logerror()


_lw_idlebuilder()
