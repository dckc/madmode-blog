# ia-drop: drag photos into a folder; they go to archive.org

Drop a folder of photos into `~/Pictures/ia-drop/` and, once copying has
been quiet for 30 seconds, it becomes the archive.org item
`dckc-<folder>`; for example, `pdtv26 build 1/` becomes
<https://archive.org/details/dckc-pdtv26-build-1>. Loose files go to
`dckc-photos-YYYY-MM`. Dropping more into a folder of the same name later
adds to the same item.

Each folder needs an `info.md`, as archive.org's web uploader needs a
description and tags. YAML front matter takes archive.org's metadata
field names; the body is the description:

```markdown
---
title: Ultimate DIY TV remote
creator: Dan Connolly
date: 2026-11-21
language: eng
subject: [tv, diy, raspberry pi pico]
---
A Raspberry Pi Pico as an IR remote for the family TV.
```

`make template` puts a blank one in Caja's "Create New Document" menu
(right-click in a folder). `subject` and a description are required; a folder without them waits in
the inbox, and a notice says what's missing. `title` defaults to the
folder name; `mediatype`, `collection`, and `licenseurl` have defaults
that front matter can override. `info.md` itself isn't uploaded.

Uploaded files move to `~/Pictures/ia-uploaded/<item>/`; a desktop
notification gives the item's URL. If an upload fails, its files stay in
the inbox, and the watcher stops: archive.org may be refusing (its spam
filter, for one), and more requests won't help. Once that's sorted out,
`systemctl --user start ia-drop.path` resumes; `--checksum` skips files
already sent. An hourly retry timer, `ia-drop.timer`, is installed but
not enabled.

The uploader runs confined by bwrap: it sees the nix store, DNS config,
the two folders, and the archive.org keys read-only; not the rest of
`$HOME`, nor D-Bus. See [ia-drop.service](ia-drop.service).

Uploads are public, with metadata as-is (including GPS location) and
licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
New items can take a few minutes to appear.

See also [madmode-blog#108: use archive.org, IPFS for commons, esp
media](https://github.com/dckc/madmode-blog/issues/108).

## Setup

Once, store archive.org keys in `~/.config/internetarchive/ia.ini`:

```
nix run nixpkgs#internetarchive -- configure
```

Then, as with toybox-wallet in vattr97, the code goes in its own nix
profile, `~/.local/state/nix/profiles/ia-drop`, and systemd links the
units from there:

```
make enable     # nix profile install, systemctl --user link + enable
make upgrade    # after changing the code
make status
```
