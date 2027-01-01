# lw_attackmove.py - attack move pressed together with left click.
# If the left button is already down when the attack move ability is created, stock AbilityTarget.Init takes the
# mouse away (and the server cancels the ability), so the click is lost. Here that held click orders the attack move.
# Python 3.4; all names local (autorun scripts share one global namespace). Delete this file to undo.
def _lw_attackmove():
    import os
    import time
    import traceback

    try:
        from core.abilities.attackmove import AbilityAttackMove

        if '_lw_heldclick' in AbilityAttackMove.__dict__:
            return
        baseinit = AbilityAttackMove.Init
        basedoability = AbilityAttackMove.DoAbility
        lastorder = {}  # owner number -> time of the last attack move

        def Init(self):
            # With Z or speed held a new attack move is readied right after an order, while the button can still
            # be down. The recent order check stops one click from ordering again and again.
            heldclick = (not self.autocasted and self.player.IsLeftPressed() and
                         time.time() - lastorder.get(self.ownernumber, 0) > 0.25)
            if heldclick:
                # Keep the server from cancelling the ability when the base Init clears the mouse
                self.cancelonmouselost = False
            baseinit(self)
            if heldclick and not self.stopped:
                self.OnLeftMouseButtonPressed()

        def DoAbility(self):
            if not self.autocasted:
                lastorder[self.ownernumber] = time.time()
            basedoability(self)

        AbilityAttackMove.Init = Init
        AbilityAttackMove.DoAbility = DoAbility
        AbilityAttackMove._lw_heldclick = True
    except Exception:
        with open(os.path.join(os.getcwd(), 'lw_attackmove.err'), 'a') as f:
            f.write(traceback.format_exc())


_lw_attackmove()
