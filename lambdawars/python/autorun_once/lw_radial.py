# lw_radial.py - Space+A radial attack move. Click or drag a circle: the units (army and builders) closest to its center
# (more for a bigger circle) are selected and attack move there. Right click or escape cancels.
# Needs the binds: "SPACE" "+lw_space", "a" "+lw_hotkey_a". The overlay is made once and only hidden, deleting it crashed the game.
# All work is done in a per frame method, the overlay panel itself only takes the clicks.
# Python 3.4; all names local (autorun scripts share one global namespace). Delete this file to undo (and the binds).
def _lw_radial():
    import os
    import math
    import time
    import weakref
    import traceback

    def logerror():
        with open(os.path.join(os.getcwd(), 'lw_radial.err'), 'a') as f:
            f.write(traceback.format_exc())

    def log(text):
        with open(os.path.join(os.getcwd(), 'lw_radial.log'), 'a') as f:
            f.write(time.strftime('%H:%M:%S ') + text + '\n')

    try:
        from srcbase import Color, EF_NOSHADOW, RenderMode_t
        from srcbuiltins import RegisterTickMethod, RegisterPerFrameMethod
        from vmath import Vector
        from input import ButtonCode_t
        from vgui import vgui_input, GetClientMode
        from vgui.controls import Panel
        from utils import ScreenWidth, ScreenHeight
        from gameinterface import engine, concommand
        from entities import C_HL2WarsPlayer, MouseTraceData, CBaseAnimating, Activity
        from particles import CNewParticleEffect
        from materials import glowobjectmanager
        import hotkeymgr
        from core.units import basecombat, unitlist
        from core.abilities.base import ClientDoAbility
        from core.hud.units import HudUnitsContainer

        if hasattr(basecombat, '_lw_radial_commands'):
            return

        unitstep = 40.0  # world units of extra radius for each extra unit
        dragpixels = 6  # less mouse movement than this is a click, which picks one unit

        state = {'space': False, 'spaceused': False, 'aradial': False, 'panel': None}
        containers = weakref.WeakSet()  # unit card panels of the HUD
        # mines, scrap and builders stay out of the radial attack move
        notunits = ('scrap', 'combine_mine', 'combine_mine_cloaked',
                    'unit_combine_citizen', 'unit_rebel_engineer', 'unit_stalker', 'unit_xen_slave')

        baseinit = HudUnitsContainer.__init__
        baseontick = HudUnitsContainer.OnTick

        def Init(self, *args, **kwargs):
            baseinit(self, *args, **kwargs)
            containers.add(self)

        def OnTick(self):
            containers.add(self)
            baseontick(self)

        HudUnitsContainer.__init__ = Init
        HudUnitsContainer.OnTick = OnTick

        def showcards(units):
            """Show units in the unit card without selecting them."""
            for container in list(containers):
                if not container.IsVisible():
                    continue
                cls = container.defaultunitpanelclass
                if container.curunitpanelclass != cls:
                    current = container.unitpanels[container.curunitpanelclass]
                    if current:
                        current.SetVisible(False)
                    if not container.unitpanels[cls]:
                        container.unitpanels[cls] = cls(container, container.config)
                        container.unitpanels[cls].SetPos(0, 0)
                        container.unitpanels[cls].SetSize(container.GetWide(), container.GetTall())
                    container.curunitpanelclass = cls
                panel = container.unitpanels[cls]
                panel.SetVisible(True)
                panel.UpdateUnits(units)

        def restorecards():
            player = C_HL2WarsPlayer.GetLocalHL2WarsPlayer()
            if player:
                for container in list(containers):
                    container.OnSelectionChanged(player)

        def createghost(unit):
            """Full model of the unit, standing in the circle while dragging. Client side only."""
            info = unit.unitinfo
            modelname = unit.GetModelName() or info.modelname or (info.modellist[0] if info.modellist else None)
            if not modelname:
                log('preview: unit has no model name')
                return None
            engine.LoadModel(modelname)
            ghost = CBaseAnimating()
            ghost.SetAbsOrigin(unit.GetAbsOrigin())
            ghost.SetAbsAngles(unit.GetAbsAngles())
            ghost.SetModelScale(unit.GetModelScale())
            ghost.AddEffects(EF_NOSHADOW)
            if not ghost.InitializeAsClientEntity(modelname, False):
                log('preview: could not create %s' % modelname)
                return None
            # Hologram look: player color, added on top of what is behind it
            ghost.SetRenderMode(RenderMode_t.kRenderTransAdd)
            color = unit.GetTeamColor()  # each channel 0 to 1
            ghost.SetRenderColor(int(color.x * 255), int(color.y * 255), int(color.z * 255))
            ghost.SetRenderAlpha(170)
            try:
                idle = ghost.SelectWeightedSequence(Activity(ghost.LookupActivity('ACT_IDLE')))
                if idle >= 0:  # -1 means the model has no such animation
                    ghost.SetCycle(0.0)
                    ghost.ResetSequence(idle)
            except Exception:
                pass  # the model then stands in its default pose
            # Outline drawn over the finished picture, so fog of war does not darken it
            ghost.lwglow = glowobjectmanager.RegisterGlowObject(ghost, color, 1.0, True, True, -1)
            log('preview: %s' % modelname)
            return ghost

        def removeghost(ghost):
            # The outline goes first, it must not outlive the model
            glowobjectmanager.UnregisterGlowObject(ghost.lwglow)
            ghost.Remove()

        def formation(center, radius, count):
            """Spots spiralling out from the center, staying inside the circle."""
            spacing = min(40.0, radius * 0.85 / math.sqrt(count)) if count else 0.0
            spots = []
            for i in range(count):
                distance = spacing * math.sqrt(i)
                angle = i * 2.39996  # golden angle, spreads the spots evenly
                spots.append(center + Vector(math.cos(angle) * distance, math.sin(angle) * distance, 0.0))
            return spots

        class RadialPanel(Panel):
            def __init__(self):
                Panel.__init__(self, GetClientMode().GetViewport(), 'LWRadialPanel')

                self.SetPos(0, 0)
                self.SetSize(ScreenWidth(), ScreenHeight())
                self.SetZPos(1000)
                self.SetPaintBackgroundEnabled(False)
                self.SetPaintEnabled(True)
                self.SetKeyBoardInputEnabled(False)
                self.SetMouseInputEnabled(True)
                # A popup gets mouse input of its own, on top of the rest of the HUD
                try:
                    self.MakePopup()
                    self.SetKeyBoardInputEnabled(False)
                    self.SetMouseInputEnabled(True)
                except Exception:
                    logerror()

                self.Reset()

            def Reset(self):
                self.polled = False  # the press was read from the button state, not from a click event
                self.painted = False
                self.center = None  # world position, set while dragging
                self.presspos = None
                self.radius = 0.0
                self.picked = []
                self.released = False
                self.cancel = False
                self.ghosts = {}  # unit entindex -> preview model
                self.circle = None
                self.oldcircle = None
                self.circlesize = 0.0
                self.order = None  # (units, center) once released
                self.SetMouseInputEnabled(True)
                self.SetVisible(True)

            def ClearPreview(self):
                for unit in self.picked:
                    if unit:
                        unit.OnOutSelectionBox()
                self.picked = []
                for ghost in self.ghosts.values():
                    if ghost:
                        removeghost(ghost)
                self.ghosts = {}
                self.RemoveCircle()

            def RemoveCircle(self):
                self.RemoveOldCircle()
                if self.circle:
                    self.circle.StopEmission(False, True, False, False)
                    self.circle = None

            def RemoveOldCircle(self):
                if self.oldcircle:
                    self.oldcircle.StopEmission(False, True, False, False)
                    self.oldcircle = None

            def Close(self):
                # Hide only. Deleting a panel while the game still uses it crashes the game
                self.ClearPreview()
                self.order = None
                self.center = None
                vgui_input().SetMouseCapture(0)
                self.SetMouseInputEnabled(False)
                self.SetVisible(False)

            def Abort(self):
                self.Close()
                restorecards()

            def Pick(self):
                player = C_HL2WarsPlayer.GetLocalHL2WarsPlayer()
                ground = player.GetMouseData().groundendpos
                x, y = vgui_input().GetCursorPos()
                dragged = math.hypot(x - self.presspos[0], y - self.presspos[1]) >= dragpixels
                self.radius = (ground - self.center).Length2D() if dragged else 0.0
                units = [u for u in unitlist[player.GetOwnerNumber()]
                         if not u.isbuilding and u.unitinfo.name not in notunits and
                         u.IsSelectableByPlayer(player, [])]
                units.sort(key=lambda u: ((u.GetAbsOrigin() - self.center).Length2D(), u.entindex()))
                picked = units[:1 + int(self.radius / unitstep)]
                if picked != self.picked:
                    self.ShowPicked(picked)
                    showcards(picked)

                size = max(self.radius, 24.0)
                self.RemoveOldCircle()
                if not self.circle or abs(size - self.circlesize) >= 0.5:
                    self.oldcircle = self.circle
                    self.circle = CNewParticleEffect.Create(None, 'unit_circle')  # the game's selection circle
                    self.circle.SetControlPoint(0, self.center + Vector(0.0, 0.0, 8.0))
                    if picked:
                        self.circle.SetControlPoint(1, picked[0].GetTeamColor())
                    self.circle.SetControlPoint(2, Vector(size, size, 0.0))
                    self.circlesize = size

                shimmer = int(160 + 35 * math.sin(time.time() * 9.0))
                for unit, spot in zip(picked, formation(self.center, self.radius, len(picked))):
                    ghost = self.ghosts.get(unit.entindex())
                    if ghost:
                        ghost.SetAbsOrigin(spot)
                        ghost.SetRenderAlpha(shimmer)

            def ShowPicked(self, picked):
                """Move the game's selection circle and the preview models to the newly picked units."""
                for unit in picked:
                    if unit not in self.picked:
                        unit.OnInSelectionBox()
                        self.ghosts[unit.entindex()] = createghost(unit)
                for unit in self.picked:
                    if unit not in picked and unit:
                        unit.OnOutSelectionBox()
                        ghost = self.ghosts.pop(unit.entindex(), None)
                        if ghost:
                            removeghost(ghost)
                self.picked = picked

            def OnMousePressed(self, code):
                try:
                    log('click event %s' % code)
                    if code != ButtonCode_t.MOUSE_LEFT:
                        self.cancel = True
                    elif self.center is None and not self.order:
                        self.Start()
                except Exception:
                    logerror()

            def OnMouseDoublePressed(self, code):
                self.OnMousePressed(code)

            def OnMouseReleased(self, code):
                try:
                    if code == ButtonCode_t.MOUSE_LEFT:
                        self.Release()
                except Exception:
                    logerror()

            def Start(self):
                player = C_HL2WarsPlayer.GetLocalHL2WarsPlayer()
                self.center = Vector(player.GetMouseData().groundendpos)
                self.presspos = vgui_input().GetCursorPos()
                vgui_input().SetMouseCapture(self.GetVPanel())
                log('center %.0f %.0f' % (self.center.x, self.center.y))

            def Release(self):
                if self.center is not None and not self.order:
                    self.released = True

            def Finish(self):
                self.Pick()
                units = list(self.picked)
                log('released, radius %.0f, %d units' % (self.radius, len(units)))
                vgui_input().SetMouseCapture(0)
                self.SetMouseInputEnabled(False)
                self.released = False
                if not units:
                    self.Abort()
                    return
                self.order = (units, self.center)
                mark = getattr(basecombat, '_lw_clickmark', None)
                if mark:
                    mark('attackmove', self.center)
                RegisterTickMethod(self.SelectPicked, 0.02, False)

            def SelectPicked(self):
                try:
                    if not self.order:
                        return
                    units = [u for u in self.order[0] if u and u.IsAlive()]
                    center = self.order[1]
                    self.Close()
                    if not units:
                        restorecards()
                        return
                    self.order = (units, center)
                    log('selecting')
                    player = C_HL2WarsPlayer.GetLocalHL2WarsPlayer()
                    player.ClearSelection(False)
                    engine.ServerCommand('player_clearselection')
                    player.MakeSelection(units)
                    # Order a moment later, so the server has the new selection
                    RegisterTickMethod(self.IssueOrder, 0.1, False)
                except Exception:
                    logerror()

            def PollMouse(self):
                isdown = getattr(vgui_input(), 'IsMouseDown', None)
                if not isdown:
                    return
                if isdown(ButtonCode_t.MOUSE_RIGHT):
                    self.cancel = True
                elif self.center is None and isdown(ButtonCode_t.MOUSE_LEFT):
                    log('button down, no click event yet')
                    self.polled = True
                    self.Start()
                elif self.polled and not isdown(ButtonCode_t.MOUSE_LEFT):
                    self.Release()

            def IssueOrder(self):
                try:
                    if not self.order:
                        return
                    units, center = self.order
                    self.order = None
                    units = [u for u in units if u and u.IsAlive()]
                    if not units:
                        return
                    player = C_HL2WarsPlayer.GetLocalHL2WarsPlayer()
                    mousedata = MouseTraceData()
                    mousedata.endpos = center
                    mousedata.groundendpos = center
                    if not any('attackmove' in u.abilitiesbyname for u in units):
                        log('no unit can attack move, ordering a move')
                        player.SimulateOrderUnits(mousedata)  # same path as right clicking the minimap
                        return
                    log('ordering attack move')
                    if ClientDoAbility(player, 'attackmove', units[0].GetUnitType()):
                        player.MinimapClick(mousedata)  # same path as ordering on the minimap
                        log('attack move ordered')
                except Exception:
                    logerror()

            def Frame(self):
                try:
                    if self.order or not self.IsVisible():
                        return
                    self.PollMouse()
                    if self.cancel or vgui_input().IsKeyDown(ButtonCode_t.KEY_ESCAPE):
                        self.Abort()
                    elif self.released:
                        self.Finish()
                    elif self.center is not None:
                        self.Pick()
                except Exception:
                    logerror()
                    self.Abort()

            def Paint(self):
                try:
                    if not self.painted:
                        self.painted = True
                        log('overlay painting')
                except Exception:
                    logerror()
                    self.cancel = True

        def presshotkey(command):
            if hotkeymgr.hotkeysystem:
                hotkeymgr.hotkeysystem.HandleHotKeyIntern([command])

        def cc_space_down(args):
            state['space'] = True
            state['spaceused'] = False

        def cc_space_up(args):
            state['space'] = False
            if not state['spaceused']:
                engine.ClientCommand('wars_jumptolastnotification')  # what space did before

        def cc_a_down(args):
            state['aradial'] = state['space']
            if not state['space']:
                presshotkey('+hotkey_a')
                return
            state['spaceused'] = True
            try:
                if state['panel']:
                    state['panel'].Reset()
                else:
                    state['panel'] = RadialPanel()
                    RegisterPerFrameMethod(state['panel'].Frame)
                log('armed')
            except Exception:
                logerror()

        def cc_a_up(args):
            if not state['aradial']:
                presshotkey('-hotkey_a')
            state['aradial'] = False

        # Keep the references, or the commands go away with this function
        basecombat._lw_radial_commands = [
            concommand('+lw_space', 'Radial attack move modifier', 0)(cc_space_down),
            concommand('-lw_space', 'Radial attack move modifier', 0)(cc_space_up),
            concommand('+lw_hotkey_a', 'Hotkey a, or radial attack move with space', 0)(cc_a_down),
            concommand('-lw_hotkey_a', 'Hotkey a, or radial attack move with space', 0)(cc_a_up),
        ]
        log('loaded')
    except Exception:
        logerror()


if isclient:
    _lw_radial()
