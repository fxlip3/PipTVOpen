"""This computer on the home network, and what may stand between it and the TV.

The TV and the computer only find each other on the same home network. When they do not, the usual causes are
the Windows firewall, a network marked as "Public", a VPN, or two different networks (a guest Wi-Fi).
`facts()` asks Windows what it knows; `findings()` turns that into a short list a person can act on.
Nothing here changes anything on the computer.
"""
import ipaddress
import json
import os
import socket
import subprocess
import sys
import urllib.request

# words in the name of a network adapter that mean "this is a VPN"
VPN_WORDS = ('vpn', 'wireguard', 'wintun', 'tap-windows', 'tap-nordvpn', 'nordlynx', 'tailscale', 'zerotier',
             'hamachi', 'anyconnect', 'forticlient', 'fortinet', 'globalprotect', 'pangp', 'proton', 'mullvad',
             'surfshark', 'expressvpn', 'warp')

DOMAIN, PRIVATE, PUBLIC = 1, 2, 4       # kinds of network for the Windows firewall (a bit each)
TCP, ANY_PROTOCOL = 6, 256


def local_ip() -> str:
    """This computer's address on the home network."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('192.168.0.1', 9))       # no packet is sent: it only picks the outgoing interface
        return s.getsockname()[0]
    except OSError:
        return '127.0.0.1'
    finally:
        s.close()


def is_home_address(address: str) -> bool:
    """An address a home network gives out (not this computer talking to itself, not "no address yet")."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.version == 4 and ip.is_private and not ip.is_loopback and not ip.is_link_local


def local_addresses() -> list[str]:
    """Every home-network address of this computer, the one used to reach the internet first."""
    found = [local_ip()]
    try:
        found += [info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    keep = []
    for address in found:
        if is_home_address(address) and address not in keep:
            keep.append(address)
    return keep


def same_network(a: str, b: str, prefix: int = 24) -> bool:
    try:
        return ipaddress.ip_address(b) in ipaddress.ip_network(f'{a}/{prefix}', strict=False)
    except ValueError:
        return False


def neighbours(address: str) -> list[str]:
    """The other addresses of the same home network (the 254 around this one)."""
    try:
        network = ipaddress.ip_network(f'{address}/24', strict=False)
    except ValueError:
        return []
    return [str(host) for host in network.hosts() if str(host) != address]


def piptv_at(port: int, timeout: float = 1.5) -> bool:
    """Is a PipTV server already answering on this port of this computer?"""
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/api', timeout=timeout) as resp:
            return json.load(resp).get('piptv') == 'ok'
    except (OSError, ValueError, AttributeError):
        return False


def program_paths() -> list[str]:
    """The program file(s) Windows sees listening for the TV: what a firewall rule would name."""
    found = [sys.executable, getattr(sys, '_base_executable', '')]
    if os.name == 'nt':
        try:
            import ctypes
            buffer = ctypes.create_unicode_buffer(32768)
            if ctypes.windll.kernel32.GetModuleFileNameW(None, buffer, len(buffer)):
                found.append(buffer.value)
        except (AttributeError, OSError):
            pass
    keep = []
    for path in found:
        for form in (path, os.path.realpath(path)) if path else ():
            if form and os.path.normcase(form) not in [os.path.normcase(k) for k in keep]:
                keep.append(form)
    return keep


# What Windows knows, as JSON. Only single quotes inside: the whole text travels as one command-line argument.
_QUESTIONS = r'''
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$ErrorActionPreference = 'SilentlyContinue'
$programs = @($env:PIPTV_PROGRAMS -split '\|' | Where-Object { $_ })
$interfaces = @([System.Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() | ForEach-Object {
  $p = $_.GetIPProperties()
  $v4 = @($p.UnicastAddresses | Where-Object { $_.Address.AddressFamily -eq 'InterNetwork' } |
    ForEach-Object { @{ ip = $_.Address.ToString(); prefix = [int]$_.PrefixLength } })
  $gw = @($p.GatewayAddresses | Where-Object { $_.Address.AddressFamily -eq 'InterNetwork' -and
    $_.Address.ToString() -ne '0.0.0.0' }).Count -gt 0
  @{ name = $_.Name; description = $_.Description; kind = $_.NetworkInterfaceType.ToString();
     up = ($_.OperationalStatus -eq 'Up'); addresses = $v4; gateway = $gw }
})
$firewall = $null
try {
  $fw = New-Object -ComObject HNetCfg.FwPolicy2
  $current = [int]$fw.CurrentProfileTypes
  $profiles = @(1, 2, 4 | Where-Object { $current -band $_ } | ForEach-Object {
    @{ bit = $_; enabled = [bool]$fw.FirewallEnabled($_); block_all = [bool]$fw.BlockAllInboundTraffic($_);
       default_block = ([int]$fw.DefaultInboundAction($_) -eq 0) } })
  $rules = @($fw.Rules | Where-Object { $_.Direction -eq 1 -and $_.Enabled } | Where-Object {
      ($programs -contains $_.ApplicationName) -or
      (-not $_.ApplicationName -and -not $_.ServiceName -and $_.LocalPorts) } | ForEach-Object {
    @{ name = $_.Name; program = $_.ApplicationName; allow = ([int]$_.Action -eq 1); profiles = [int]$_.Profiles;
       protocol = [int]$_.Protocol; ports = $_.LocalPorts } })
  $firewall = @{ current = $current; profiles = $profiles; rules = $rules }
} catch { }
@{ interfaces = $interfaces; firewall = $firewall } | ConvertTo-Json -Depth 6 -Compress
'''


def facts(programs: list[str] | None = None, timeout: float = 30) -> dict:
    """{'interfaces': [...], 'firewall': {...} | None} as Windows tells it; {} when it cannot be asked."""
    if os.name != 'nt':
        return {}
    shell = os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'WindowsPowerShell', 'v1.0',
                         'powershell.exe')
    env = dict(os.environ, PIPTV_PROGRAMS='|'.join(programs if programs is not None else program_paths()))
    try:
        done = subprocess.run([shell, '-NoProfile', '-NonInteractive', '-Command', _QUESTIONS], capture_output=True,
                              timeout=timeout, env=env, creationflags=0x08000000)       # no console window
        answer = json.loads(done.stdout.decode('utf-8-sig', 'replace').strip() or '{}')
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}
    return answer if isinstance(answer, dict) else {}


def _as_list(value) -> list:
    """PowerShell writes a list of one thing as the thing itself."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _covers(rule: dict, port: int) -> bool:
    """Does this firewall rule speak about TCP connections arriving at `port`?"""
    if rule.get('protocol') not in (TCP, ANY_PROTOCOL):
        return False
    ports = str(rule.get('ports') or '*').replace(' ', '')
    if ports == '*':
        return True
    for part in ports.split(','):
        low, _, high = part.partition('-')
        if low.isdigit() and int(low) <= port <= int(high if high.isdigit() else low):
            return True
    return False


def firewall_verdict(firewall: dict | None, port: int, programs: list[str]) -> dict:
    """What the Windows firewall does to a TV calling this program on `port`.

    {'state': 'unknown' | 'off' | 'allowed' | 'blocked', 'why': 'block_all' | 'block_rule' | 'no_rule',
     'public': the network is marked as Public}
    """
    profiles = _as_list((firewall or {}).get('profiles'))
    if not profiles:
        return {'state': 'unknown', 'public': False}
    public = bool(int(firewall.get('current') or 0) & PUBLIC)
    active = [p for p in profiles if p.get('enabled')]
    if not active:
        return {'state': 'off', 'public': public}
    names = {os.path.normcase(p) for p in programs}
    rules = _as_list(firewall.get('rules'))
    for profile in active:
        bit = int(profile.get('bit') or 0)
        if profile.get('block_all'):
            return {'state': 'blocked', 'why': 'block_all', 'public': public}
        about_us = [r for r in rules if int(r.get('profiles') or 0) & bit and _covers(r, port)
                    and (not r.get('program') or os.path.normcase(r['program']) in names)]
        if any(not r.get('allow') for r in about_us):           # for Windows, one "block" beats every "allow"
            return {'state': 'blocked', 'why': 'block_rule', 'public': public}
        if not about_us and profile.get('default_block', True):
            return {'state': 'blocked', 'why': 'no_rule', 'public': public}
    return {'state': 'allowed', 'public': public}


def vpns(interfaces) -> list[str]:
    """Names of the VPN connections that are on."""
    found = []
    for item in _as_list(interfaces):
        if not item.get('up') or not _as_list(item.get('addresses')):
            continue
        words = f"{item.get('name', '')} {item.get('description', '')}".lower()
        if item.get('kind') in ('Ppp', 'Tunnel') or any(word in words for word in VPN_WORDS):
            found.append(item.get('name') or item.get('description') or 'VPN')
    return found


def findings(*, on: bool, port: int, wanted_port: int, addresses: list[str], tv: dict, talked: float | None,
             known: dict, programs: list[str]) -> list[dict]:
    """The connection between this computer and the TV, as a list of {'code', 'level', ...details}.

    level: 'ok', 'info', 'warn' or 'bad'. `tv` is what the program knows about the TV ({'state': ...});
    `talked` is how many seconds ago the TV last asked this computer for something (None: never);
    `known` is what facts() returned.
    """
    out = []
    talking = talked is not None and talked < 180       # proof that nothing is in the way, whatever Windows says

    if on:
        out.append({'code': 'power_on', 'level': 'ok'})
        if port != wanted_port:
            out.append({'code': 'port_moved', 'level': 'info', 'port': port, 'wanted': wanted_port})
    else:
        out.append({'code': 'power_off', 'level': 'bad'})

    if addresses:
        out.append({'code': 'network_ok', 'level': 'ok', 'address': addresses[0]})
    else:
        out.append({'code': 'no_network', 'level': 'bad'})

    for name in vpns(known.get('interfaces')):
        out.append({'code': 'vpn', 'level': 'info' if talking else 'warn', 'name': name})

    verdict = firewall_verdict(known.get('firewall'), port, programs)
    if talking or verdict['state'] == 'allowed':
        out.append({'code': 'firewall_ok', 'level': 'ok'})
    elif verdict['state'] == 'off':
        out.append({'code': 'firewall_off', 'level': 'ok'})
    elif verdict['state'] == 'blocked':
        out.append({'code': 'firewall_' + verdict['why'], 'level': 'bad', 'public': verdict['public']})
    else:
        out.append({'code': 'firewall_unknown', 'level': 'info'})

    state = tv.get('state', 'none')
    if state == 'none':
        out.append({'code': 'tv_none', 'level': 'info'})
    elif state == 'unreachable':
        elsewhere = bool(addresses) and is_home_address(tv.get('ip', '')) and \
            not any(same_network(a, tv['ip']) for a in addresses)
        out.append({'code': 'tv_other_network' if elsewhere else 'tv_unreachable', 'level': 'bad',
                    'ip': tv.get('ip', ''), 'address': addresses[0] if addresses else ''})
    elif state == 'ok':
        out.append({'code': 'tv_ok', 'level': 'ok', 'name': tv.get('name', '')})
        if tv.get('developer') is False:
            out.append({'code': 'tv_no_developer', 'level': 'warn'})
        if on:
            out.append({'code': 'tv_talking', 'level': 'ok'} if talking else {'code': 'tv_silent', 'level': 'info'})
        if tv.get('ecp') in ('limited', 'disabled'):
            out.append({'code': 'ecp_limited', 'level': 'info'})
    return out


SYSTEM_PAGES = {
    'firewall': [os.path.join(os.environ.get('SystemRoot', r'C:\Windows'), 'System32', 'control.exe'),
                 '/name', 'Microsoft.WindowsFirewall', '/page', 'pageConfigureApps'],
    'network': 'ms-settings:network-status',
}


def open_system(name: str) -> bool:
    """Open one of Windows' own settings pages, where the user changes things (PipTV changes nothing there)."""
    page = SYSTEM_PAGES.get(name)
    if page is None or os.name != 'nt':
        return False
    try:
        if isinstance(page, str):
            os.startfile(page)  # noqa: S606 - a fixed address of Windows' settings
        else:
            subprocess.Popen(page, creationflags=0x08000000)  # noqa: S603 - a fixed command
    except OSError:
        return False
    return True
