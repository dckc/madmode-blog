# reach: alert by way of healthchecks.io when a tailnet host can't be reached
# Usage:  make -C dotfiles -f reach.mk HOST=<host> <target>
# One check per host, period 15 min. Its ping URL is a user-scoped systemd
# credential (systemd-creds --user), so no keyring or login is needed.

HOST =
CREDS = $(HOME)/.config/credstore.encrypted
UNITS = $(HOME)/.config/systemd/user

TARGETS = \
	$(HOME)/.local/bin/reach-check \
	$(UNITS)/reach@.service \
	$(UNITS)/reach@.timer

## install the script and the template units
all: $(TARGETS)
	systemctl --user daemon-reload

$(HOME)/.local/bin/reach-check:
	ln -sf $(CURDIR)/bin/reach-check $@

$(UNITS)/reach@.service $(UNITS)/reach@.timer:
	ln -sf $(CURDIR)/systemd/user/$(notdir $@) $@

host-given:
	@test -n "$(HOST)" || { echo "usage: make -f reach.mk HOST=<host> ..." >&2; exit 1; }

## store HOST's ping URL; paste it at the prompt (not echoed)
cred: host-given
	mkdir -p $(CREDS) && chmod 700 $(CREDS)
	umask 077 && systemd-ask-password --echo=no "$(HOST) ping URL:" | systemd-creds --user encrypt --name=reach-$(HOST) - $(CREDS)/reach-$(HOST)

## run HOST's check once and show its log
try: host-given all
	systemctl --user start reach@$(HOST).service
	journalctl --user -u reach@$(HOST).service -n 5 --no-pager

## start HOST's timer
enable: host-given all
	systemctl --user enable --now reach@$(HOST).timer

.PHONY: all host-given cred try enable
