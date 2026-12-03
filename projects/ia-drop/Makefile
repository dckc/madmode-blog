PROFILE=$(HOME)/.local/state/nix/profiles/ia-drop
UNITS=$(PROFILE)/lib/systemd/user

help: ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "%-10s %s\n", $$1, $$2}'

check: ## run the doctests and the DisciplinedPython checker
	python3 -I -m doctest ia_drop.py
	~/projects/awesome-ocap/tools/disciplined_python_check.py ia_drop.py

$(PROFILE): ## install into its own nix profile
	nix profile install --profile $(PROFILE) .

upgrade: $(PROFILE) ## rebuild the profile from this checkout
	nix profile upgrade --profile $(PROFILE) --all
	systemctl --user daemon-reload

# ia-drop.timer (hourly retry) is linked but not enabled: after a
# refusal, retrying on a schedule doesn't help.
enable: $(PROFILE) ## link the units and start watching ~/Pictures/ia-drop
	systemctl --user link $(UNITS)/ia-drop.service $(UNITS)/ia-drop.path $(UNITS)/ia-drop.timer
	systemctl --user enable --now ia-drop.path

TEMPLATES=$(shell xdg-user-dir TEMPLATES)

template: $(TEMPLATES)/info.md ## info.md in Caja's "Create New Document" menu

# a copy, not a link to the nix store: new files would come out read-only
$(TEMPLATES)/info.md: info.md
	install -m 644 $< $@

INBOX=$(HOME)/Pictures/ia-drop

about: $(INBOX)/about-ia-drop.md ## a note in the inbox: what is this?

$(INBOX)/about-ia-drop.md: about-ia-drop.md
	sed -e 's|@HOME@|$(HOME)|g' -e 's|@CHECKOUT@|$(CURDIR)|g' $< > $@

status: ## watcher state and recent uploads
	systemctl --user list-units 'ia-drop.*' --all
	journalctl --user -u ia-drop -n 20 --no-pager

.PHONY: help check upgrade enable template about status
