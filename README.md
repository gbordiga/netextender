# nx-vpn-panel

Unofficial bar widget for SonicWall NetExtender (`nxcli`), modeled on the Tailscale panel. Not affiliated with or endorsed by SonicWall.

## Install

Install directly from the repository:

```sh
omarchy plugin add https://github.com/gbordiga/netextender --enable
```

Or copy this folder to `~/.config/omarchy/plugins/io.github.gbordiga.nx-vpn-panel/`, then:

```sh
omarchy plugin enable io.github.gbordiga.nx-vpn-panel
omarchy bar put io.github.gbordiga.nx-vpn-panel --section right
```

## Dependencies

- SonicWall NetExtender 10.3.6 with `nxcli` at `/opt/netextender/nxcli`
- `NEService` running locally
- Python 3, used only to run the bundled `netextender-ctl.py` helper
- `secret-tool` (`libsecret`, optional), used only to store, read, and clear saved connection passwords in the keyring

The plugin was tested with NetExtender 10.3.6. Another build of 10.3.6 is accepted. A different CLI version still runs, and the panel shows a warning, because the helper reads `nxcli` prompts and command output.

The plugin does not install NetExtender, does not start a second shell, and does not require sudo. NetExtender stores profiles and settings under `/etc/SonicWall/NetExtender/Config/`. Those files are readable by local users; the helper never copies profile or proxy passwords into the panel JSON.

`systemctl is-active NEService` is used only to read whether the service is running.

## Usage

- Left click opens the panel
- Right click toggles the VPN
- Middle click refreshes

The connected view keeps the address, DNS suffix, duration, and traffic in sight. Connection details open from an icon button to the left of the settings icon. Server, protocol, DNS, routes, throughput, and tunnel mode stay under the summary.

The panel saves, edits, and deletes connections without passing `--always-trust`. For self-signed firewall certificates, `nxcli connect` prompts interactively in the panel where you can view the certificate presented by the VPN client and choose whether to trust it (or install the firewall CA in your system trust store). A settings icon to the left of the connection switch opens certificates, advanced options, proxy, and logs. Add is a plus icon on the right of the Connections heading. While the tunnel is up, an info icon beside Connections explains that you must disconnect before editing connections, and choosing a connection does not show an error. Errors stay at the bottom of the panel. Edit and delete are icons on the right of each connection. Arrow keys move through the settings icon, the connection switch, the plus icon, the connection list, and the edit and delete icons. The connection form has a password field. A password entered there is stored in the Omarchy keyring and supplied on the next connection. Leaving the field blank while editing keeps the saved password. The key icon on the connection forgets it. Sign-in prompts from `nxcli connect` stay in the panel: password, domain, one-time codes, PIN, certificate choice, notices, and menus. When the one-time code menu only offers entering the code or quitting, the panel asks for the code directly. A password typed at sign-in is used for that connection only. SAML still opens the system browser, then the panel waits for the session. Disconnect runs in the background.

Changing a saved connection, certificate, settings, or proxy asks you to disconnect first, because `nxcli` ignores those commands while the tunnel is up.

The widget checks NetExtender status on the interval in `refreshIntervalSec` (default 15 seconds, minimum 5). While the panel is open it checks every 2 seconds. Log export writes to a private `0700` directory under `~/.local/state/io.github.gbordiga.nx-vpn-panel/logs`.

## Configure

```sh
omarchy bar move io.github.gbordiga.nx-vpn-panel --section right
```

## Remove

```sh
omarchy plugin remove io.github.gbordiga.nx-vpn-panel
```

## Maintenance

Provided as-is on a best-effort basis. Tested with NetExtender 10.3.6; PRs and forks are welcome.
