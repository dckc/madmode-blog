{
  description = "ia-drop: photos dropped in a folder go to archive.org";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { self, nixpkgs }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};
      inherit (pkgs) lib;
      python3 = pkgs.python3.withPackages (ps: [ ps.pyyaml ]);

      # `ia-drop INBOX DONE`, with the ia and notify-send it runs.
      # User units, as installed in the nix profile
      # ~/.local/state/nix/profiles/ia-drop, a path that survives
      # upgrades: `systemctl --user link` them (see Makefile).
      iaDrop = pkgs.runCommand "ia-drop" { } ''
        lib=$out/lib/ia-drop
        mkdir -p $lib $out/bin $out/lib/systemd/user
        cp ${./ia_drop.py} $lib/ia_drop.py
        ${python3}/bin/python3 -I -m doctest $lib/ia_drop.py
        cat > $out/bin/ia-drop <<SH
        #!${pkgs.runtimeShell}
        export PATH=${lib.makeBinPath [ pkgs.internetarchive ]}
        exec ${python3}/bin/python3 -I $lib/ia_drop.py "\$@"
        SH
        # outside the sandbox: show its notices, one per line
        cat > $out/bin/ia-drop-notify <<SH
        #!${pkgs.runtimeShell}
        [ -s "\$1" ] || exit 0
        while IFS= read -r line; do
          ${pkgs.libnotify}/bin/notify-send ia-drop "\$line"
        done < "\$1"
        SH
        chmod +x $out/bin/ia-drop $out/bin/ia-drop-notify
        for u in service path timer; do
          cp ${./.}/ia-drop.$u $out/lib/systemd/user/
        done
      '';
    in
    {
      packages.${system}.default = iaDrop;
    };
}
