# Lambda Wars controls and macro tweaks

Mods for [Lambda Wars](https://store.steampowered.com/app/270370/). Server-side features work only in games you host.

## Install

Close the game, copy the `lambdawars` folder over the one in your Lambda Wars install, then add these binds to
`lambdawars/cfg/config.cfg` and `config_rts.cfg`:

```
bind "a" "+lw_hotkey_a"
bind "d" "+lw_hotkey_d"
bind "g" "lw_idle_builder"
bind "SPACE" "+lw_space"
bind "F1" "lw_select_army"
bind "F2" "lw_select_production"
bind "F4" "lw_repeat_pause"
```

## Features

| Key | What it does |
| --- | --- |
| Z + click | Attack move that registers a fast click |
| Space + A, click or drag | Radial attack move (builders excluded) |
| D, click or drag a box | Defend: selected units escort and take hits for the targets |
| F1 | Select all army units |
| G | Select the next idle builder |
| Right-click a build button | Auto-repeat, one selected building per click |
| F2 / F4 | Select production buildings / pause auto-repeat |

Also: single click on a unit card selects that unit, colored command cursors, colored click markers, and status
icons on production buildings.

The take cover cursor and marker hook a separate cover mod (`python/lwcover`) that is not part of this repo.
Without it those two log an error and everything else works.
