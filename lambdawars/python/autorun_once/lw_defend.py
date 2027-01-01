# lw_defend.py - defend command. With army units selected: D, then click a unit (or drag a selection box over several).
# The selected units follow those units, stand between them and the closest enemy, and take their hits.
# Another order to a defender ends its defending. Needs the bind: "d" "+lw_hotkey_d", and lw_selection.py for
# the army filter. The behavior runs on the server, so it works in games you host.
# Python 3.4; all names local (autorun scripts share one global namespace). Delete this file (and the bind) to undo.
def _lw_defend():
    import os
    import math
    import time
    import traceback

    def log(text):
        with open(os.path.join(os.getcwd(), 'lw_defend.log'), 'a') as f:
            f.write(time.strftime('%H:%M:%S ') + ('client ' if isclient else 'server ') + text + '\n')

    def logerror():
        log(traceback.format_exc())

    def server():
        from vmath import Vector
        from srcbuiltins import RegisterTickMethod
        from gameinterface import concommand
        from utils import UTIL_GetCommandClient
        from entities import D_HT
        from playermgr import SimulatedPlayer
        from core.units import unitlist, basecombat
        from core.units.base import UnitBaseShared
        from core.abilities.base import AbilityBase

        if hasattr(basecombat, '_lw_defend_server'):
            return

        hitrange = 220.0  # a defender this close takes the hits for the unit it defends
        threatrange = 700.0  # enemies this close to a defended unit are stood against
        spacing = 46.0  # room per defender, about one unit wide
        firstrow = 56.0  # distance of the front row (or ring) from the defended unit
        rowsize = 6  # defenders per curved row facing an enemy
        leadtime = 1.0  # aim this many seconds ahead of a moving unit
        movespeed = 40.0  # faster than this counts as moving
        interval = 0.25  # least time between two orders for one defender

        guards = {}  # defender entindex -> record
        state = {'redirecting': False}

        def alive(unit):
            return bool(unit) and unit.IsAlive()

        def release(unit):
            if unit and guards.pop(unit.entindex(), None):
                log('stopped defending: %s' % unit.entindex())

        def closestthreat(target):
            owner = target.GetOwnerNumber()
            origin = target.GetAbsOrigin()
            best, bestdist = None, threatrange
            for other, units in list(unitlist.items()):
                if other == owner:
                    continue
                for unit in units:
                    if not alive(unit) or unit.IRelationType(target) != D_HT:
                        continue
                    dist = (unit.GetAbsOrigin() - origin).Length2D()
                    if dist < bestdist:
                        best, bestdist = unit, dist
            return best

        def slots(center, count, toward):
            """Places around the center. With an enemy (toward is the angle to it): curved rows on that side."""
            spots = []
            row = 0
            while len(spots) < count:
                radius = firstrow + row * spacing
                left = count - len(spots)
                if toward is None:
                    n = min(left, int(2 * math.pi * radius / spacing))
                    angles = [2 * math.pi * i / n for i in range(n)]
                else:
                    n = min(left, rowsize + row * 2)
                    step = spacing / radius
                    angles = [toward + step * (i - (n - 1) / 2.0) for i in range(n)]
                for angle in angles:
                    spots.append(center + Vector(math.cos(angle) * radius, math.sin(angle) * radius, 0.0))
                row += 1
            return spots

        def order(record, spot, shoot):
            defender = record['defender']
            now = time.time()
            if now - record['ordered'] < interval:
                return
            # keep the current order while it still leads to about the right place in the right way
            if defender.orders and record['spot'] and record['shoot'] == shoot and (spot - record['spot']).Length2D() < 24.0:
                return
            record['ordered'], record['spot'], record['shoot'] = now, spot, shoot
            defender.ClearAllOrders()
            handles = [defender.GetHandle()]
            if shoot and 'attackmove' in defender.abilitiesbyname:
                defender.AttackMove(spot, selection=handles)
            else:
                defender.MoveOrderInternal(spot, selection=handles, findhidespot=False)

        def follow(target, records):
            threat = closestthreat(target)
            origin = target.GetAbsOrigin()
            velocity = target.GetAbsVelocity()
            moving = velocity.Length2D() > movespeed
            center = Vector(origin)
            if moving:  # where the unit will be, so faster defenders get in front of it
                center = center + Vector(velocity.x * leadtime, velocity.y * leadtime, 0.0)
            toward = None
            if threat:
                away = threat.GetAbsOrigin() - center
                toward = math.atan2(away.y, away.x)
            # front places first, each taken by the closest defender still free, so paths do not cross
            free = sorted(records, key=lambda r: r['defender'].entindex())
            for spot in slots(center, len(free), toward):
                record = min(free, key=lambda r: (r['defender'].GetAbsOrigin() - spot).Length2D())
                free.remove(record)
                if (record['defender'].GetAbsOrigin() - spot).Length2D() > 24.0:
                    # run while the unit runs or the place is far; attack move only for the last bit
                    near = (record['defender'].GetAbsOrigin() - spot).Length2D() < 150.0
                    order(record, spot, bool(threat) and not moving and near)
                elif threat and not moving:
                    order(record, spot, True)  # in place: face the enemy and fire

        def think():
            groups = {}
            for index, record in list(guards.items()):
                try:
                    if not alive(record['defender']) or not alive(record['target']):
                        del guards[index]
                        continue
                    groups.setdefault(record['target'].entindex(), []).append(record)
                except Exception:
                    logerror()
                    guards.pop(index, None)
            for records in groups.values():
                try:
                    follow(records[0]['target'], records)
                except Exception:
                    logerror()
                    for record in records:
                        guards.pop(record['defender'].entindex(), None)

        # Take the hits: damage from an enemy to a defended unit goes to the closest defender in reach
        basetakedamage = UnitBaseShared.OnTakeDamage

        def OnTakeDamage(self, dmg_info):
            if guards and not state['redirecting']:
                try:
                    attacker = dmg_info.GetAttacker()
                    if attacker and attacker.IsUnit() and attacker.IRelationType(self) == D_HT:
                        origin = self.GetAbsOrigin()
                        near = []
                        for record in list(guards.values()):
                            defender = record['defender']
                            if record['target'] == self and alive(defender) and defender != self:
                                dist = (defender.GetAbsOrigin() - origin).Length2D()
                                if dist <= hitrange:
                                    near.append((dist, defender.entindex(), defender))
                        if near:
                            state['redirecting'] = True  # the defender's own defenders do not pass it on again
                            try:
                                min(near)[2].TakeDamage(dmg_info)
                            finally:
                                state['redirecting'] = False
                            return 0
                except Exception:
                    logerror()
            return basetakedamage(self, dmg_info)

        UnitBaseShared.OnTakeDamage = OnTakeDamage

        # A player's own order ends defending. Orders from this script come from a simulated player.
        baseorder = basecombat.UnitBaseCombat.Order
        baseaddunit = AbilityBase.AddUnit

        def Order(self, player):
            release(self)
            return baseorder(self, player)

        def AddUnit(self, unit):
            if guards and not getattr(self, 'autocasted', False) and not isinstance(getattr(self, 'player', None), SimulatedPlayer):
                release(unit)
            baseaddunit(self, unit)

        basecombat.UnitBaseCombat.Order = Order
        AbilityBase.AddUnit = AddUnit

        def cc_defend(args):
            try:
                player = UTIL_GetCommandClient()
                if not player:
                    return
                words = args.ArgS().replace('"', '').split()
                if len(words) != 2:
                    return
                defenders, targets = [[int(i) for i in word.split(',')] for word in words]
                owner = player.GetOwnerNumber()
                units = dict((u.entindex(), u) for u in unitlist[owner] if alive(u))
                targets = [units[i] for i in targets if i in units]
                defenders = [units[i] for i in defenders if i in units and units[i] not in targets]
                if not targets:
                    return
                for n, defender in enumerate(defenders):
                    if defender.isbuilding or not defender.CanPlayerControlUnit(player):
                        continue
                    # spread the defenders evenly over the defended units
                    guards[defender.entindex()] = {'defender': defender, 'target': targets[n % len(targets)],
                                                   'ordered': 0.0, 'spot': None, 'shoot': False}
                log('%d defending %d' % (len(defenders), len(targets)))
                think()
            except Exception:
                logerror()

        basecombat._lw_defend_server = concommand('lw_defend', 'Units defend other units', 0)(cc_defend)
        basecombat._lw_defend_think = think
        RegisterTickMethod(think, 0.2, True)
        log('loaded')

    def client():
        from vmath import Vector
        from input import ButtonCode_t
        from vgui import vgui_input, GetClientMode, surface
        from vgui.controls import Panel
        from utils import ScreenWidth, ScreenHeight, GetVectorInScreenSpace
        from srcbuiltins import RegisterPerFrameMethod
        from gameinterface import engine, concommand
        from entities import C_HL2WarsPlayer
        import hotkeymgr
        from core.units import unitlist, basecombat

        if hasattr(basecombat, '_lw_defend_client'):
            return

        dragpixels = 6  # less mouse movement than this is a click
        state = {'panel': None, 'passed': False}

        class DefendPanel(Panel):
            """Invisible overlay that takes the click or drag. Made once and only hidden."""
            def __init__(self):
                Panel.__init__(self, GetClientMode().GetViewport(), 'LWDefendPanel')
                self.SetPos(0, 0)
                self.SetSize(ScreenWidth(), ScreenHeight())
                self.SetZPos(1000)
                self.SetPaintBackgroundEnabled(False)
                try:
                    self.MakePopup()
                except Exception:
                    logerror()
                try:
                    from vgui import cursors
                    self.SetCursor(cursors.GetCursor('resource/arrows/lw_defend_cursor.cur'))
                except Exception:
                    logerror()
                self.picked = []
                self.Reset([])

            def Reset(self, defenders):
                self.Clear()
                self.defenders = defenders
                self.center = None
                self.box = None
                self.released = False
                self.cancel = False
                self.polled = False
                self.SetKeyBoardInputEnabled(False)
                self.SetMouseInputEnabled(True)
                self.SetVisible(True)

            def Clear(self):
                for unit in self.picked:
                    if unit:
                        unit.OnOutSelectionBox()
                self.picked = []

            def Close(self):
                self.Clear()
                self.center = None
                vgui_input().SetMouseCapture(0)
                self.SetMouseInputEnabled(False)
                self.SetVisible(False)

            def Start(self):
                player = C_HL2WarsPlayer.GetLocalHL2WarsPlayer()
                data = player.GetMouseData()
                self.center = Vector(data.groundendpos)
                self.hovered = data.ent
                self.presspos = vgui_input().GetCursorPos()
                self.dragged = False
                vgui_input().SetMouseCapture(self.GetVPanel())

            def Pick(self):
                player = C_HL2WarsPlayer.GetLocalHL2WarsPlayer()
                x, y = vgui_input().GetCursorPos()
                if math.hypot(x - self.presspos[0], y - self.presspos[1]) >= dragpixels:
                    self.dragged = True
                own = [u for u in unitlist[player.GetOwnerNumber()] if u.IsAlive() and not u.isbuilding]

                def distance(unit):
                    return (unit.GetAbsOrigin() - self.center).Length2D()

                if self.dragged:
                    # a box on screen, like normal selecting
                    x0, x1 = sorted((self.presspos[0], x))
                    y0, y1 = sorted((self.presspos[1], y))
                    self.box = (x0, y0, x1, y1)

                    def inbox(unit):
                        onscreen, ux, uy = GetVectorInScreenSpace(unit.GetAbsOrigin() + Vector(0.0, 0.0, 32.0))
                        return onscreen and x0 <= ux <= x1 and y0 <= uy <= y1

                    picked = [u for u in own if u not in self.defenders and inbox(u)]
                else:
                    # a click: the unit under the cursor, otherwise one right next to the click
                    picked = [u for u in own if u == self.hovered]
                    if not picked:
                        near = sorted((distance(u), u.entindex(), u) for u in own if distance(u) <= 64.0)
                        picked = [near[0][2]] if near else []

                for unit in picked:
                    if unit not in self.picked:
                        unit.OnInSelectionBox()
                for unit in self.picked:
                    if unit and unit not in picked:
                        unit.OnOutSelectionBox()
                self.picked = picked

            def Paint(self):
                if not self.box:
                    return
                x0, y0, x1, y1 = [int(v) for v in self.box]
                surface().DrawSetColor(90, 220, 90, 35)
                surface().DrawFilledRect(x0, y0, x1, y1)
                surface().DrawSetColor(90, 220, 90, 230)
                for edge in ((x0, y0, x1, y0 + 2), (x0, y1 - 2, x1, y1), (x0, y0, x0 + 2, y1), (x1 - 2, y0, x1, y1)):
                    surface().DrawFilledRect(*edge)

            def Finish(self):
                self.Pick()
                targets = list(self.picked)
                defenders = [u for u in self.defenders if u and u.IsAlive() and u not in targets]
                self.Close()
                log('defend: %d units defend %d' % (len(defenders), len(targets)))
                mark = getattr(basecombat, '_lw_clickmark', None)
                if mark and targets and defenders:  # a ring where clicked; under each unit for a box
                    for spot in ([u.GetAbsOrigin() for u in targets] if self.dragged else [self.center]):
                        mark('defend', spot)
                if targets and defenders:
                    engine.ServerCommand('lw_defend %s %s' % (','.join(str(u.entindex()) for u in defenders),
                                                              ','.join(str(u.entindex()) for u in targets)))

            def OnMousePressed(self, code):
                if code != ButtonCode_t.MOUSE_LEFT:
                    self.cancel = True
                elif self.center is None:
                    try:
                        self.Start()
                    except Exception:
                        logerror()

            def OnMouseDoublePressed(self, code):
                self.OnMousePressed(code)

            def OnMouseReleased(self, code):
                if code == ButtonCode_t.MOUSE_LEFT and self.center is not None:
                    self.released = True

            def Frame(self):
                if not self.IsVisible():
                    return
                try:
                    isdown = getattr(vgui_input(), 'IsMouseDown', None)
                    if isdown:  # backup in case the click events do not arrive
                        if isdown(ButtonCode_t.MOUSE_RIGHT):
                            self.cancel = True
                        elif self.center is None and isdown(ButtonCode_t.MOUSE_LEFT):
                            self.polled = True
                            self.Start()
                        elif self.polled and not isdown(ButtonCode_t.MOUSE_LEFT):
                            self.released = True
                    if self.cancel or vgui_input().IsKeyDown(ButtonCode_t.KEY_ESCAPE):
                        self.Close()
                    elif self.released:
                        self.Finish()
                    elif self.center is not None:
                        self.Pick()
                except Exception:
                    logerror()
                    self.Close()

        def presshotkey(command):
            if hotkeymgr.hotkeysystem:
                hotkeymgr.hotkeysystem.HandleHotKeyIntern([command])

        def cc_d_down(args):
            state['passed'] = False
            try:
                player = C_HL2WarsPlayer.GetLocalHL2WarsPlayer()
                if player:
                    army = basecombat._lw_army_units(player)
                    selected = list(player.GetSelection())
                    if any(u in army for u in selected):
                        if state['panel']:
                            state['panel'].Reset([u for u in selected if u in army])
                        else:
                            state['panel'] = DefendPanel()
                            state['panel'].Reset([u for u in selected if u in army])
                            RegisterPerFrameMethod(state['panel'].Frame)
                        return
            except Exception:
                logerror()
            # no army units selected: D does what it did before (build menus)
            state['passed'] = True
            presshotkey('+hotkey_d')

        def cc_d_up(args):
            if state['passed']:
                presshotkey('-hotkey_d')

        basecombat._lw_defend_client = [
            concommand('+lw_hotkey_d', 'Defend, or hotkey d', 0)(cc_d_down),
            concommand('-lw_hotkey_d', 'Defend, or hotkey d', 0)(cc_d_up),
        ]
        log('loaded')

    try:
        if isserver:
            server()
        if isclient:
            client()
    except Exception:
        logerror()


_lw_defend()
