"""Talking to a Roku TV, against a pretend one that behaves like the real thing (tests/helpers.FakeRoku)."""
import socketserver
import threading
import time

import pytest
from helpers import TV_PASSWORD as PASSWORD
from helpers import TV_USER as USER

from piptv import roku


def test_digest_header_matches_the_rfc_example():
    tv = roku.Roku('tv', 'Mufasa', 'Circle Of Life')
    challenge = {'realm': 'testrealm@host.com', 'qop': 'auth,auth-int', 'nonce': 'dcd98b7102dd2f0e8b11d0f600bfb0c093',
                 'opaque': '5ccc069c403ebaf9f0171e9517f40e41'}
    header = tv._authorization('GET', '/dir/index.html', challenge, cnonce='0a4f113b')['Authorization']
    assert 'response="6629fae49393a05397450978507c4ef1"' in header                # RFC 2617, section 3.5
    assert 'opaque="5ccc069c403ebaf9f0171e9517f40e41"' in header and 'nc=00000001' in header
    assert tv._authorization('GET', '/', {}) == {}


def test_install_uploads_once_and_already_authenticated(fake_tv, tmp_path):
    (tmp_path / 'manifest').write_text('title=Test')
    (tmp_path / 'big.bin').write_bytes(b'x' * 600_000)         # as big as the real package
    tv = roku.Roku(f'127.0.0.1:{fake_tv.server_port}', USER, PASSWORD)
    assert tv.install({'server': 'http://192.168.0.10:8090/'}, str(tmp_path)) == ['Install Success.']
    assert 'POST' not in fake_tv.denied                         # the package never went out without the password
    (path, body), = fake_tv.uploads
    assert path == '/plugin_install' and b'filename="piptv.zip"' in body and b'name="mysubmit"' in body
    assert len(body) > 1000


def test_screenshot(fake_tv):
    tv = roku.Roku(f'127.0.0.1:{fake_tv.server_port}', USER, PASSWORD)
    assert tv.screenshot() == b'\x89PNG fake screen'
    assert [p for p, _ in fake_tv.uploads] == ['/plugin_inspect']


def test_wrong_password_is_reported_before_uploading(fake_tv, tmp_path):
    (tmp_path / 'manifest').write_text('title=Test')
    tv = roku.Roku(f'127.0.0.1:{fake_tv.server_port}', USER, 'wrong')
    assert tv.check_password() is False
    with pytest.raises(PermissionError):
        tv.install({'server': 'http://x/'}, str(tmp_path))
    assert fake_tv.uploads == [] and 'POST' not in fake_tv.denied
    assert roku.Roku(f'127.0.0.1:{fake_tv.server_port}', USER, PASSWORD).check_password() is True


def test_an_address_that_is_not_a_roku_installer_is_not_a_right_password():
    """The user typed the address of something else (the router): its page answers without asking for a password."""
    import http.server

    class Router(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header('Content-Length', '2')
            self.end_headers()
            self.wfile.write(b'ok')

        def log_message(self, *args):
            pass

    with http.server.ThreadingHTTPServer(('127.0.0.1', 0), Router) as router:
        threading.Thread(target=router.serve_forever, daemon=True).start()
        with pytest.raises(OSError):
            roku.Roku(f'127.0.0.1:{router.server_port}', USER, PASSWORD).check_password()
        router.shutdown()


def test_keys_through_the_developer_shell():
    received = []

    class Shell(socketserver.StreamRequestHandler):
        def handle(self):
            for line in self.rfile:
                received.append(line.decode().strip())

    with socketserver.TCPServer(('127.0.0.1', 0), Shell) as srv:
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        roku.Roku('127.0.0.1').dev_press(['Down', 'Right*2', 'wait=0.01', 'Select', 'k'], pause=0,
                                         port=srv.server_address[1])
        deadline = time.time() + 5
        while len(received) < 5 and time.time() < deadline:
            time.sleep(0.02)
        srv.shutdown()
        thread.join(5)
    assert received == ['press d', 'press r', 'press r', 'press s', 'press k']


# ---------------------------------------------------------------- what the TV says about itself

def test_state_of_a_tv_that_lets_itself_be_asked(fake_tv):
    tv = roku.Roku(fake_tv.address, USER, PASSWORD)
    assert tv.status() == {'name': 'TV da Sala', 'model': 'Pretend 4K', 'power': 'PowerOn', 'ecp': 'enabled',
                           'developer': True, 'app': False, 'app_version': '', 'open': False}
    fake_tv.dev_app, fake_tv.opened = ('PipTV', '0.2.1'), True
    status = tv.status()
    assert (status['app'], status['app_version'], status['open']) == (True, '0.2.1', True)
    fake_tv.dev_app = ('Another App', '9.9.9')          # developer mode holds one app, and it is not ours
    status = tv.status()
    assert (status['app'], status['app_version'], status['other_app']) == (False, '', 'Another App')
    tv.launch()
    assert fake_tv.asked == ['/launch/dev'] and tv.pc_address() == '127.0.0.1'


def test_state_of_a_tv_with_control_by_apps_restricted(fake_tv):
    """Like the TVs with "Control by mobile apps" set to Limited: they will not list the apps nor open one."""
    import urllib.error
    fake_tv.mode, fake_tv.dev_app = 'limited', ('PipTV', '0.2.1')
    tv = roku.Roku(fake_tv.address, USER, PASSWORD)
    status = tv.status()                                # the developer shell still says what is installed
    assert (status['ecp'], status['app'], status['app_version']) == ('limited', True, '0.2.1')
    with pytest.raises(urllib.error.HTTPError) as refused:
        tv.launch()
    assert refused.value.code == 403
    tv.dev_press(['Home', 'Down*2'], pause=0.05)
    deadline = time.time() + 5
    while len(fake_tv.keys) < 3 and time.time() < deadline:
        time.sleep(0.02)
    assert fake_tv.keys == ['h', 'd', 'd']


def test_version_of_the_app_that_comes_with_the_program(tmp_path):
    assert roku.app_version().count('.') == 2 and roku.app_version() != '0.0.0'
    (tmp_path / 'manifest').write_text('title=PipTV\nmajor_version=1\nminor_version=12\nbuild_version=3\n')
    assert roku.app_version(str(tmp_path)) == '1.12.3' and roku.app_version(str(tmp_path / 'nothing')) == ''
    assert roku.is_newer('0.3.0', '0.2.1') and roku.is_newer('0.10.0', '0.9.9') and roku.is_newer('1.0.0', '')
    assert not roku.is_newer('0.3.0', '0.3.0') and not roku.is_newer('0.2.9', '0.3.0')


# ---------------------------------------------------------------- finding the TVs of the house

def test_finding_rokus_by_knocking_on_the_addresses(fake_tv):
    with socketserver.TCPServer(('127.0.0.1', 0), socketserver.BaseRequestHandler) as not_a_roku:
        threading.Thread(target=not_a_roku.serve_forever, daemon=True).start()
        found = roku.discover(hosts=['127.0.0.1'], ssdp=None, addresses=[])
        assert found == [{'ip': '127.0.0.1', 'name': 'TV da Sala', 'model': 'Roku TV', 'developer': True,
                          'power': 'PowerOn', 'ecp': 'enabled'}]
        # a device with the port open that is not a Roku is not listed
        assert roku.discover(hosts=['127.0.0.1'], port=not_a_roku.server_address[1], ssdp=None, addresses=[]) == []
        not_a_roku.shutdown()
    assert roku.discover(hosts=[], ssdp=None, addresses=[]) == []


def test_finding_rokus_by_asking_around(fake_tv):
    """SSDP: the question goes to everybody and each Roku answers where it is."""
    import socket
    heard = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as everybody:
        everybody.bind(('127.0.0.1', 0))
        everybody.settimeout(5)

        def a_roku():
            question, sender = everybody.recvfrom(2048)
            heard.append(question)
            for location in (b'http://8.8.8.8:8060/', b'http://192.168.0.77:8060/'):   # speaking for others
                everybody.sendto(b'HTTP/1.1 200 OK\r\nST: roku:ecp\r\nLocation: ' + location + b'\r\n\r\n', sender)
            everybody.sendto(b'HTTP/1.1 200 OK\r\nCache-Control: max-age=3600\r\nST: roku:ecp\r\n'
                             b'USN: uuid:roku:ecp:PRETEND\r\nLocation: http://127.0.0.1:%d/\r\n\r\n'
                             % fake_tv.server_port, sender)

        thread = threading.Thread(target=a_roku, daemon=True)
        thread.start()
        found = roku.discover(wait=1.5, hosts=[], ssdp=everybody.getsockname(), addresses=[])
        thread.join(5)
    assert [d['name'] for d in found] == ['TV da Sala']
    assert heard[0].startswith(b'M-SEARCH * HTTP/1.1\r\n') and b'ST: roku:ecp\r\n' in heard[0]


def test_finding_rokus_from_the_command_line(fake_tv, monkeypatch, capsys):
    from piptv import cli
    assert cli.main(['roku', 'find']) == 0                      # (in a test, nothing is looked for by default)
    assert 'No Roku found' in capsys.readouterr().out
    search = roku.discover
    monkeypatch.setattr(roku, 'discover', lambda: search(hosts=['127.0.0.1'], ssdp=None, addresses=[]))
    assert cli.main(['roku', 'find']) == 0
    assert 'TV da Sala (Roku TV) · developer mode on' in capsys.readouterr().out
