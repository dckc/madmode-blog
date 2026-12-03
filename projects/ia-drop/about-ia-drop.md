Drop a folder of photos here, with an `info.md` (Create New Document → info.md), and it goes up to archive.org as a public item, then moves to `~/Pictures/ia-uploaded`.

- source code: [ia_drop.py](file://@CHECKOUT@/ia_drop.py), in madmode-blog's [projects/ia-drop](file://@CHECKOUT@/README.md) (branch `ia-drop`)
- as installed: [ia_drop.py](file://@HOME@/.local/state/nix/profiles/ia-drop/lib/ia-drop/ia_drop.py), in the nix profile `~/.local/state/nix/profiles/ia-drop`
- service: [ia-drop.service](file://@HOME@/.local/state/nix/profiles/ia-drop/lib/systemd/user/ia-drop.service), watched by [ia-drop.path](file://@HOME@/.local/state/nix/profiles/ia-drop/lib/systemd/user/ia-drop.path)
- log: `journalctl --user -u ia-drop -f`
