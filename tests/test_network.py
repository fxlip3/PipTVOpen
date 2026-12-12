"""How the TV and the computer find each other, and what the program says when they do not."""
import json
import os
import socket
import threading

import pytest

from piptv import network, server
from piptv.library import Library

EXE = r'C:\Program Files\PipTV\PipTV.exe'


def ask(port, question=b'PIPTV?', wait=3.0):
    """What a TV app hears back after shouting on the network (here: straight to this computer)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(wait)
        s.sendto(question, ('127.0.0.1', port))
        try:
            return json.loads(s.recvfrom(2048)[0])
        except TimeoutError:
            return None


def test_the_server_answers_the_tv_that_is_looking_for_it(tmp_path):
    with server.Server(Library([str(tmp_path)]), 0) as srv:
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            assert srv.beacon is not None and srv.beacon.port not in (0, 8090)      # tests never use the real port
            answer = ask(srv.beacon.port)
            assert answer == {'piptv': 'ok', 'port': srv.port, 'api': server.API_LEVEL, 'version': answer['version']}
            assert ask(srv.beacon.port, b'piptv? 1\r\n')['port'] == srv.port          # tolerant with how it is asked
            assert ask(srv.beacon.port, b'who is there', wait=0.4) is None            # and silent with strangers
            beacon = srv.beacon
        finally:
            srv.shutdown()
    thread.join(5)
    beacon.join(5)
    assert not beacon.is_alive()                # turned off with the server: nothing keeps answering


def test_a_search_port_that_cannot_be_opened_does_not_stop_the_server(tmp_path, monkeypatch):
    def refuse(*args, **kwargs):
        raise OSError('no')

    said = []
    monkeypatch.setattr(server, 'Beacon', refuse)
    with server.Server(Library([str(tmp_path)]), 0, log=said.append) as srv:
        assert srv.beacon is None and 'will not find this computer' in said[0]


def test_addresses_of_the_home_network():
    assert network.is_home_address('192.168.0.10') and network.is_home_address('10.0.0.7')
    for other in ('127.0.0.1', '169.254.10.20', '8.8.8.8', 'fe80::1', 'nonsense', ''):
        assert not network.is_home_address(other), other
    assert network.same_network('192.168.0.10', '192.168.0.200')
    assert not network.same_network('192.168.0.10', '192.168.1.10') and not network.same_network('x', '192.168.1.10')
    around = network.neighbours('192.168.0.10')
    assert len(around) == 253 and '192.168.0.10' not in around and around[0] == '192.168.0.1'
    assert network.neighbours('nonsense') == []
    assert all(network.is_home_address(a) for a in network.local_addresses())


def firewall(*rules, current=network.PRIVATE, enabled=True, block_all=False):
    return {'current': current, 'rules': list(rules),
            'profiles': [{'bit': bit, 'enabled': enabled, 'block_all': block_all, 'default_block': True}
                         for bit in (1, 2, 4) if current & bit]}


def rule(allow=True, program=EXE, profiles=0x7fffffff, protocol=network.TCP, ports='*'):
    return {'name': 'x', 'program': program, 'allow': allow, 'profiles': profiles, 'protocol': protocol, 'ports': ports}


def test_what_the_firewall_does_to_the_tv():
    def verdict(fw, port=8090):
        return network.firewall_verdict(fw, port, [EXE.upper()])       # Windows does not care about upper/lower case

    assert verdict(None) == {'state': 'unknown', 'public': False}
    assert verdict({'profiles': None}) == {'state': 'unknown', 'public': False}
    assert verdict(firewall(enabled=False)) == {'state': 'off', 'public': False}
    assert verdict(firewall(rule())) == {'state': 'allowed', 'public': False}
    assert verdict(firewall()) == {'state': 'blocked', 'why': 'no_rule', 'public': False}
    # the user answered "Cancel" when Windows asked: that leaves a rule that blocks, and it beats the ones that allow
    assert verdict(firewall(rule(), rule(allow=False)))['why'] == 'block_rule'
    assert verdict(firewall(rule(), block_all=True))['why'] == 'block_all'
    # allowed only on "Private" networks, and this one is marked as "Public"
    assert verdict(firewall(rule(profiles=network.PRIVATE), current=network.PUBLIC)) == \
        {'state': 'blocked', 'why': 'no_rule', 'public': True}
    assert verdict(firewall(rule(profiles=network.PUBLIC), current=network.PUBLIC))['state'] == 'allowed'
    # rules about another program, about UDP only or about other ports say nothing about us
    assert verdict(firewall(rule(program=r'C:\other.exe')))['state'] == 'blocked'
    assert verdict(firewall(rule(protocol=17)))['state'] == 'blocked'
    assert verdict(firewall(rule(program='', ports='80,443')))['state'] == 'blocked'
    assert verdict(firewall(rule(program='', ports='80, 8000-8100')))['state'] == 'allowed'
    assert verdict(firewall(rule(program='', ports='8090')), port=8091)['state'] == 'blocked'
    # PowerShell writes a list with one thing as the thing itself
    one = firewall(rule())
    one['rules'], one['profiles'] = one['rules'][0], one['profiles'][0]
    assert verdict(one)['state'] == 'allowed'


WIFI = {'name': 'Wi-Fi', 'description': 'Some Wi-Fi card', 'kind': 'Wireless80211', 'up': True, 'gateway': True,
        'addresses': [{'ip': '192.168.0.10', 'prefix': 24}]}
VPN = {'name': 'Work', 'description': 'WireGuard Tunnel', 'kind': 'Ethernet', 'up': True, 'gateway': False,
       'addresses': {'ip': '10.8.0.2', 'prefix': 24}}
TV = {'state': 'ok', 'ip': '192.168.0.50', 'name': 'Living room', 'developer': True, 'ecp': 'enabled'}


def codes(**changes):
    args = {'on': True, 'port': 8090, 'wanted_port': 8090, 'addresses': ['192.168.0.10'], 'tv': TV, 'talked': 5.0,
            'known': {'interfaces': [WIFI], 'firewall': firewall(rule())}, 'programs': [EXE]}
    args.update(changes)
    return {f['code']: f for f in network.findings(**args)}


def test_everything_fine():
    found = codes()
    assert list(found) == ['power_on', 'network_ok', 'firewall_ok', 'tv_ok', 'tv_talking']
    assert all(f['level'] == 'ok' for f in found.values()) and found['network_ok']['address'] == '192.168.0.10'


def test_what_can_be_in_the_way():
    assert codes(on=False)['power_off']['level'] == 'bad' and 'tv_talking' not in codes(on=False)
    assert codes(port=8091)['port_moved'] == {'code': 'port_moved', 'level': 'info', 'port': 8091, 'wanted': 8090}
    assert codes(addresses=[])['no_network']['level'] == 'bad'
    # the firewall, when the TV has not been heard from
    blocked = codes(talked=None, known={'interfaces': [WIFI], 'firewall': firewall(current=network.PUBLIC)})
    assert blocked['firewall_no_rule'] == {'code': 'firewall_no_rule', 'level': 'bad', 'public': True}
    assert blocked['tv_silent']['level'] == 'info'
    assert 'firewall_block_rule' in codes(talked=None, known={'firewall': firewall(rule(allow=False))})
    assert codes(talked=None, known={})['firewall_unknown']['level'] == 'info'
    assert codes(talked=None, known={'firewall': firewall(enabled=False)})['firewall_off']['level'] == 'ok'
    # ... but a TV that is talking to us proves the way is open, whatever the rules look like
    assert 'firewall_ok' in codes(talked=20.0, known={'firewall': firewall(rule(allow=False))})
    assert 'firewall_block_rule' in codes(talked=4000.0, known={'firewall': firewall(rule(allow=False))})
    # a VPN: a warning while the TV is silent, a note when it is not
    assert codes(talked=None, known={'interfaces': [WIFI, VPN]})['vpn'] == {'code': 'vpn', 'level': 'warn', 'name': 'Work'}
    assert codes(known={'interfaces': [WIFI, VPN]})['vpn']['level'] == 'info'
    assert 'vpn' not in codes(known={'interfaces': [WIFI, dict(VPN, up=False)]})
    # the TV
    assert codes(tv={'state': 'none'})['tv_none']['level'] == 'info'
    away = codes(tv={'state': 'unreachable', 'ip': '192.168.1.50'})['tv_other_network']
    assert away['level'] == 'bad' and away['ip'] == '192.168.1.50' and away['address'] == '192.168.0.10'
    assert codes(tv={'state': 'unreachable', 'ip': '192.168.0.50'})['tv_unreachable']['level'] == 'bad'
    limited = codes(tv=dict(TV, ecp='limited', developer=False))
    assert limited['ecp_limited']['level'] == 'info' and limited['tv_no_developer']['level'] == 'warn'


@pytest.mark.skipif(os.name != 'nt', reason='asks Windows')
def test_asking_windows_for_real():
    known = network.facts([EXE])
    assert isinstance(known, dict)
    if known:                                   # {} when Windows could not be asked: the program copes with that
        assert any(i.get('kind') == 'Loopback' for i in known['interfaces'])
        assert network.firewall_verdict(known.get('firewall'), 8090, [EXE])['state'] in ('unknown', 'off', 'allowed', 'blocked')
    assert network.program_paths() and all(os.path.isabs(p) for p in network.program_paths())


def test_only_the_two_settings_pages_can_be_opened(monkeypatch):
    opened = []
    monkeypatch.setattr(os, 'startfile', opened.append, raising=False)
    monkeypatch.setattr(network.subprocess, 'Popen', lambda command, **kwargs: opened.append(command))
    assert not network.open_system('cmd') and not network.open_system('')
    if os.name == 'nt':
        assert network.open_system('network') and network.open_system('firewall')
        assert opened == ['ms-settings:network-status', network.SYSTEM_PAGES['firewall']]


def test_only_requests_addressed_by_ip_are_answered(tmp_path):
    """DNS rebinding: a web page that points a name of its own at this computer gets nothing."""
    import http.client
    assert server.is_direct_address('192.168.0.10:8090') and server.is_direct_address('127.0.0.1')
    assert server.is_direct_address('[::1]:8090') and server.is_direct_address('localhost:8090')
    for name in ('attacker.example', 'attacker.example:8090', '', '192.168.0.10.evil.example'):
        assert not server.is_direct_address(name), name
    with server.Server(Library([str(tmp_path)]), 0) as srv:
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            def ask(host, method='GET', body=None, length=None):
                c = http.client.HTTPConnection('127.0.0.1', srv.port, timeout=5)
                c.putrequest(method, f'/k/{srv.key}/api/home', skip_host=True)
                c.putheader('Host', host)
                if body is not None or length is not None:
                    c.putheader('Content-Length', str(len(body) if length is None else length))
                c.endheaders()
                if body:
                    c.send(body)
                return c.getresponse().status

            assert ask(f'127.0.0.1:{srv.port}') == 200
            assert ask(f'attacker.example:{srv.port}') == 403
            assert ask(f'attacker.example:{srv.port}', 'POST', b'{}') == 403
            assert ask(f'127.0.0.1:{srv.port}', 'POST', b'', length=10 ** 9) == 413      # no body of a gigabyte
            assert ask(f'127.0.0.1:{srv.port}', 'POST', b'', length=-1) == 413
            assert srv.clients == {}            # (and this computer is never noted as a TV)
        finally:
            srv.shutdown()
        thread.join(5)
