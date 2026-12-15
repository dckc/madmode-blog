# https://stackoverflow.com/a/64068109
makeFileDir := $(dir $(abspath $(lastword $(MAKEFILE_LIST))))

TARGETS=$(HOME)/.gitignore $(HOME)/.gitconfig $(HOME)/.bashrc $(HOME)/.hgrc.d \
	$(HOME)/.emacs.d $(HOME)/.config/nix/nix.conf \
	$(HOME)/.local/share/file-manager/actions \
	$(HOME)/.local/share/applications/obsidian.desktop \
	$(HOME)/.local/share/applications/emacs-magit.desktop \
	$(HOME)/.local/bin/obsidian \
	$(HOME)/.local/bin/magit-status \
	$(HOME)/.local/bin/svcmon \
	$(HOME)/.local/bin/procmon.py \
	$(HOME)/.local/bin/procmon-csv \
	$(HOME)/.config/autostart/svcmon.desktop \
	$(HOME)/.config/autostart/svcmon.desktop \
	$(HOME)/.config/systemd/user/procmon.service \
	$(HOME)/.config/systemd/user/procmon.timer \
	$(HOME)/.codex/AGENTS.md \
	$(HOME)/.config/opencode/opencode.jsonc

all: $(TARGETS)

$(HOME)/.config/opencode/opencode.jsonc:
	mkdir -p $(HOME)/.config/opencode
	ln -s $(makeFileDir)opencode/opencode.jsonc $@

all: $(TARGETS)

$(HOME)/.codex/AGENTS.md:
	mkdir -p $(HOME)/.codex
	ln -s $(makeFileDir)codex/AGENTS.md $@

all: $(TARGETS)

$(HOME)/.local/share/file-manager/actions:
	mkdir -p $(HOME)/.local/share/file-manager
	ln -s $(makeFileDir)caja-actions $@

$(HOME)/.local/share/applications/obsidian.desktop:
	ln -s $(makeFileDir)applications/obsidian.desktop $@

$(HOME)/.local/share/applications/emacs-magit.desktop:
	ln -s $(makeFileDir)applications/emacs-magit.desktop $@

$(HOME)/.local/bin/obsidian:
	ln -sf $(makeFileDir)bin/obsidian $@

$(HOME)/.local/bin/magit-status:
	ln -sf $(makeFileDir)bin/magit-status $@

$(HOME)/.local/bin/svcmon:
	ln -sf $(makeFileDir)bin/svcmon $@

$(HOME)/.local/bin/procmon.py:
	ln -sf $(makeFileDir)bin/procmon.py $@

$(HOME)/.local/bin/procmon-csv:
	ln -sf $(makeFileDir)bin/procmon-csv $@

$(HOME)/.config/systemd/user/procmon.service:
	ln -sf $(makeFileDir)systemd/user/procmon.service $@

$(HOME)/.config/systemd/user/procmon.timer:
	ln -sf $(makeFileDir)systemd/user/procmon.timer $@

$(HOME)/.config/autostart/svcmon.desktop:
	ln -s $(makeFileDir)autostart/svcmon.desktop $@

$(HOME)/.config/direnv:
	ln -s $(makeFileDir)direnv $@

$(HOME)/.config/nix/nix.conf:
	mkdir -p $(HOME)/.config/nix
	ln -s $(makeFileDir)nix-config/nix.conf $@

$(HOME)/.emacs.d:
	ln -s $(makeFileDir)/emacs.d $@

$(HOME)/.gitignore:
	ln -s $(makeFileDir).gitignore $@

$(HOME)/.gitconfig:
	ln -s $(makeFileDir)/git-config $@

$(HOME)/.bashrc:
	ln -s $(makeFileDir)/bashrc $@

$(HOME)/.hgrc.d:
	ln -s $(makeFileDir)/hgrc.d $@

clean:
	rm -f $(TARGETS)

# eom (Eye of MATE) shows transparency as a checkerboard by default;
# SVGs with no background (e.g. ones styled for dark mode) are hard to read.
svg-bg-white:
	gsettings set org.mate.eom.view trans-color 'rgb(255,255,255)'
	gsettings set org.mate.eom.view transparency 'color'

.PHONY: svg-bg-white
