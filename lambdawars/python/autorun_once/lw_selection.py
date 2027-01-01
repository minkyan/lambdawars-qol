# lw_selection.py - single click on a unit in the unit card selects that unit, and lw_select_army (F1).
# Python 3.4; all names local (autorun scripts share one global namespace). Delete this file to undo.
def _lw_selection():
    import os
    import traceback

    try:
        from srcbase import IN_DUCK
        from gameinterface import engine, concommand
        from entities import C_HL2WarsPlayer
        from core.units import unitlist
        from core.units import basecombat
        from core.hud.units import BaseHudUnits

        # Workers are also dropped by name, because a unit counts as 'army' unless it says otherwise
        workers = ('unit_combine_citizen', 'unit_rebel_engineer', 'unit_stalker', 'unit_xen_slave')
        notarmy = ('scrap', 'combine_mine', 'combine_mine_cloaked')

        if '_lw_singleclick' not in BaseHudUnits.__dict__:
            baseleftclick = BaseHudUnits.OnSlotLeftClick

            def OnSlotLeftClick(self, slot):
                player = C_HL2WarsPlayer.GetLocalHL2WarsPlayer()
                # Targeting an ability on a portrait and ctrl click (whole unit type) stay as they were
                if not player or player.GetSingleActiveAbility() or player.buttons & IN_DUCK or not slot.unit:
                    baseleftclick(self, slot)
                    return
                self.OnUnitDoublePressed(slot.unit)

            BaseHudUnits.OnSlotLeftClick = OnSlotLeftClick
            BaseHudUnits._lw_singleclick = True

        def army_units(player):
            army = []
            for unit in unitlist[player.GetOwnerNumber()]:
                info = unit.unitinfo
                if unit.isbuilding or info.resource_category != 'army':
                    continue
                if info.name in workers or info.name in notarmy:
                    continue
                army.append(unit)
            return army

        basecombat._lw_army_units = army_units  # also used by lw_radial.py

        if not hasattr(basecombat, '_lw_cc_select_army'):
            def cc_select_army(args):
                player = C_HL2WarsPlayer.GetLocalHL2WarsPlayer()
                if not player:
                    return
                army = army_units(player)
                if not army:
                    return
                player.ClearSelection(False)
                engine.ServerCommand('player_clearselection')
                player.MakeSelection(army)

            # Keep a reference, or the command goes away with this function
            basecombat._lw_cc_select_army = concommand('lw_select_army', 'Selects all army units', 0)(cc_select_army)
    except Exception:
        with open(os.path.join(os.getcwd(), 'lw_selection.err'), 'a') as f:
            f.write(traceback.format_exc())


if isclient:
    _lw_selection()
