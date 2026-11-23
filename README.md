# rainworld-battery-watcher

After running `python3 karma_widget.py`, you can send commands to it (its done via DBus):

```sh
python3 karma_widget.py up | down | set N | max N
python3 karma_widget.py reinforce | lose | death
python3 karma_widget.py status | quit
```

Useful flags:

| flag | |
|---|---|
| `--source manual` | ignore the battery, only commands change karma |
| `--always-show` | don't hide when idle |
| `--scale N` | pixel scale (default 2) |
| `--no-swell` | skip the slow ring swell on level up |
| `--no-wave` | no shockwave rings |

`--help` lists the rest.

`playground.py` opens a window with buttons for every animation.
