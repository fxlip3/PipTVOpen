"""The TV app cannot run here (there is no Roku emulator). These checks read its files and catch the slips that
would otherwise only show up on a real TV: a screen piece that does not exist, a callback with no function, a
word BrightScript keeps for itself, the app and the server disagreeing about how they find each other, a text
that exists in one language only or was left outside the table of texts."""
import functools
import os
import re
import xml.etree.ElementTree as ET

import pytest

from piptv import paths, roku, server

APP = paths.roku_app_dir()
COMPONENTS = os.path.join(APP, 'components')
RESERVED = ('and', 'box', 'catch', 'each', 'else', 'end', 'exit', 'for', 'if', 'let', 'line_num', 'next', 'not',
            'objfun', 'or', 'pos', 'print', 'rem', 'return', 'run', 'step', 'stop', 'sub', 'tab', 'then', 'throw',
            'to', 'try', 'type', 'while')


def read(*parts):
    with open(os.path.join(APP, *parts), encoding='utf-8') as f:
        return f.read()


def code_of(text):
    """BrightScript without its comments and without what is inside quotes."""
    lines = []
    for line in text.splitlines():
        line = re.sub(r'"[^"]*"', '""', line)
        lines.append(re.sub(r"(?i)('|\brem\b).*$", '', line))
    return '\n'.join(lines)


def components():
    found = {}
    for name in sorted(os.listdir(COMPONENTS)):
        if name.endswith('.xml'):
            tree = ET.parse(os.path.join(COMPONENTS, name)).getroot()
            scripts = [s.get('uri') for s in tree.iter('script')]
            found[name[:-4]] = {'tree': tree, 'scripts': scripts,
                                'code': '\n'.join(read('components', uri) for uri in scripts)}
    return found


ALL = components()


def defined(component):
    return {m.lower() for m in re.findall(r'(?im)^\s*(?:sub|function)\s+(\w+)\s*\(', code_of(ALL[component]['code']))}


@pytest.mark.parametrize('name', sorted(ALL))
def test_each_component_holds_together(name):
    component = ALL[name]
    tree = component['tree']
    assert tree.tag == 'component' and tree.get('name') == name
    assert component['scripts'], 'a component with no script'
    functions = defined(name)
    assert 'init' in functions
    # every piece of the screen the script asks for is in the screen
    ids = {node.get('id') for node in tree.iter() if node.get('id')}
    for wanted in re.findall(r'findNode\("([^"]+)"\)', component['code']):
        assert wanted in ids, f'{name}: no "{wanted}" in {name}.xml'
    # every callback named in the script or in the interface is a function of this component
    for _, callback in re.findall(r'observeField\("([^"]+)",\s*"([^"]+)"\)', component['code']):
        assert callback.lower() in functions, f'{name}: nothing called {callback}'
    for field in tree.iter('field'):
        if field.get('onChange'):
            assert field.get('onChange').lower() in functions, f"{name}: nothing called {field.get('onChange')}"
    if tree.get('extends') == 'Task':
        task = re.search(r'functionName\s*=\s*"(\w+)"', component['code'])
        assert task and task.group(1).lower() in functions


def test_what_one_component_uses_of_another_exists():
    builtin = {'ContentNode', 'Font', 'Poster', 'Label', 'Rectangle', 'Group', 'Timer', 'Animation', 'Video', 'RowList',
               'LabelList', 'FloatFieldInterpolator'}
    for name, component in ALL.items():
        made = re.findall(r'CreateObject\("roSGNode",\s*"(\w+)"\)', component['code']) + \
            re.findall(r'createChild\("(\w+)"\)', component['code'])
        children = component['tree'].find('children')
        used = {node.tag for node in children.iter() if node is not children} if children is not None else set()
        for other in set(made) | used:
            assert other in builtin or other in ALL, f'{name} uses {other}, which does not exist'
        for attribute in ('itemComponentName',):
            for node in component['tree'].iter():
                if node.get(attribute):
                    assert node.get(attribute) in ALL
    # fields set from outside exist in the other component's interface
    fields = {name: {f.get('id').lower() for f in c['tree'].iter('field')} for name, c in ALL.items()}
    main = ALL['MainScene']
    screens = {node.get('id'): node.tag for node in main['tree'].find('children')}
    for screen, field in re.findall(r'm\.telas\.(\w+)\.(\w+)\s*=', main['code']):
        assert field.lower() in fields[screens[screen]] | {'visible'}, f'MainScene sets {screen}.{field}'
    for screen, field in re.findall(r'm\.telas\.(\w+)\.observeField\("(\w+)"', main['code']):
        assert field.lower() in fields[screens[screen]], f'MainScene watches {screen}.{field}'


@pytest.mark.parametrize('name', sorted(n for n in os.listdir(COMPONENTS) if n.endswith('.brs')) + ['../source/main.brs'])
def test_brightscript_blocks_and_words(name):
    code = code_of(read('components', name)).lower()
    for block in ('sub', 'function'):
        opened = len(re.findall(rf'(?m)^\s*{block}\s+\w+\s*\(', code))
        closed = len(re.findall(rf'(?m)^\s*end {block}\b', code))
        assert opened == closed, f'{name}: {opened} "{block}" for {closed} "end {block}"'
    assert len(re.findall(r'(?m)^\s*for\b', code)) == len(re.findall(r'(?m)^\s*(?:end for|next)\b', code)), name
    assert len(re.findall(r'(?m)^\s*while\b', code)) == len(re.findall(r'(?m)^\s*end while\b', code)), name
    # words BrightScript keeps for itself are never a variable, a parameter or a function of ours
    for word in RESERVED:
        assert not re.search(rf'(?m)^\s*{word}\s*=[^=]', code), f'{name}: "{word}" used as a variable'
        assert not re.search(rf'(?m)^\s*(?:sub|function)\s+{word}\s*\(', code), f'{name}: a function called "{word}"'
        assert not re.search(rf'(?m)^\s*(?:sub|function)\s+\w+\s*\([^)]*\b{word}\s+as\b', code), f'{name}: a parameter called "{word}"'


def test_the_app_and_the_server_agree_on_how_they_meet(monkeypatch):
    monkeypatch.undo()          # the real search port, not the private one the tests listen on
    find = read('components', 'FindTask.brs')
    assert f'udp.sendStr("{server.DISCOVERY_QUESTION.decode()}")' in find
    assert f'":{server.DISCOVERY_PORT}"' in find                                # where the shout goes
    assert f'port = "{server.DISCOVERY_PORT}"' in read('components', 'Connect.brs')   # the port when none is typed
    levels = re.findall(r'if level < (\d+) then|else if level > (\d+) then', find)
    assert levels == [(str(server.API_LEVEL), ''), ('', str(server.API_LEVEL))]
    for name in ('FindTask.brs', 'ApiTask.brs'):                               # the app says its version in every request
        assert f'AddHeader("{server.APP_HEADER}", CreateObject("roAppInfo").GetVersion())' in read('components', name)
    assert '"api"' in find and '"piptv"' in find and '"port"' in find and 'address + "api"' in find


def test_no_address_and_no_private_data_inside_the_app():
    for name in os.listdir(COMPONENTS):
        text = read('components', name)
        for address in re.findall(r'\d+\.\d+\.\d+\.\d+', text):
            assert address in ('255.255.255.255', '192.168.0.10', '1.2.3.4'), f'{name}: {address}'    # examples
        lines = [line for line in text.splitlines() if not line.lstrip().startswith(("'", '<!--'))]
        assert 'http://' not in '\n'.join(lines).replace('"http://" +', ''), name   # addresses are only ever built
    assert not os.path.exists(os.path.join(APP, 'config.json'))                     # written into the package at install


def test_the_package_carries_the_version_the_program_announces():
    manifest = dict(line.split('=', 1) for line in read('manifest').split('\n') if '=' in line)
    assert manifest['title'] == roku.APP_TITLE
    assert roku.app_version() == f"{manifest['major_version']}.{manifest['minor_version']}.{manifest['build_version']}"
    import io
    import json
    import zipfile
    with zipfile.ZipFile(io.BytesIO(roku.build_package(APP, {'server': 'http://192.168.0.10:8090/'}))) as package:
        names = package.namelist()
        assert {'manifest', 'source/main.brs', 'components/Connect.brs', 'components/FindTask.xml', 'config.json'} <= set(names)
        assert 'components/texts.brs' in names
        assert json.loads(package.read('config.json')) == {'server': 'http://192.168.0.10:8090/'}


# ------------------------------------------------------------------ the texts, in Portuguese and in English

TEXTS = 'texts.brs'
SCRIPTS = sorted(n for n in os.listdir(COMPONENTS) if n.endswith('.brs')) + ['../source/main.brs']
# What a Task writes in its "erro" field. The screens show it in brackets after their own sentence, as a code
# ("HTTP 500"); these two are still Portuguese words. The Tasks were left as they are.
NOT_IN_THE_TABLE = {'ApiTask.brs': {'bad JSON'}}           # error codes, shown only inside brackets
PORTUGUESE = re.compile(r'\b(Filmes?|FILME|Assistir|Continuar|Voltar|Carregando|Apagar|Conectar|Procurar|Procurando|'
                        r'Pular|Faixa|Legenda|Desligada|Nenhum|Nada|Aperte|TEMPORADAS|BIBLIOTECA|Ep|ep|PT-BR|'
                        r'faltam|assistido|atual|ainda|aqui)\b')


def pieces(line):
    """One line of BrightScript without its comment, as (the code with "" where a text was, the texts inside
    quotes, the line as it is)."""
    code, quoted, i = '', [], 0
    while i < len(line):
        if line[i] == '"':
            end = line.index('"', i + 1)
            quoted.append(line[i + 1:end])
            code += '""'
            i = end + 1
        elif line[i] == "'" or (re.match(r'(?i)rem\b', line[i:]) and not re.search(r'[\w.]$', line[:i])):
            break
        else:
            code += line[i]
            i += 1
    return code, quoted, line[:i]


@functools.lru_cache
def tables():
    """The two tables of texts.brs, {'pt': {key: text}, 'en': {key: text}}, read the strict way: inside the braces
    there is one `key: "text"` per line and nothing else (a text may be pieces joined by +, nl is a line break)."""
    text = read('components', TEXTS)
    found = {}
    for language, function in (('pt', 'txPt'), ('en', 'txEn')):
        body = re.search(rf'(?ms)^function {function}\(\) as Object\n(.*?)^end function$', text)
        assert body, f'{TEXTS}: no function {function}'
        lines = body.group(1).split('\n')
        assert [line.strip() for line in lines[:2]] == ['nl = Chr(10)', 'texts = {'], function
        assert [line.strip() for line in lines[-3:]] == ['}', 'return texts', ''], function
        table = {}
        for line in lines[2:-3]:
            entry = re.fullmatch(r' +([a-z][a-z0-9_]*): ((?:"[^"]*"|nl)(?: \+ (?:"[^"]*"|nl))*)', line)
            assert entry, f'{function}: this line is not `key: "text"`: {line.strip()}'
            key, value = entry.groups()
            assert key not in table, f'{function}: "{key}" twice'
            assert key not in RESERVED, f'{function}: "{key}" is a word BrightScript keeps for itself'
            table[key] = ''.join('\n' if part == 'nl' else part[1:-1] for part in re.findall(r'"[^"]*"|nl', value))
        found[language] = table
    return found


def asked():
    """Every tx("key") and txn("key", value) of the app: (file, line number, function, key)."""
    found = []
    for name in SCRIPTS:
        if name == TEXTS:
            continue
        for number, line in enumerate(read('components', name).split('\n'), 1):
            code, _, live = pieces(line)
            calls = re.findall(r'\b(txn?)\("([^"]*)"\s*([,)])', live)
            assert len(calls) == len(re.findall(r'\btxn?\(', code)), \
                f'{name}:{number}: tx( or txn( with a key that is not written right there, in quotes'
            for function, key, after in calls:
                assert (after == ',') == (function == 'txn'), f'{name}:{number}: tx takes one thing, txn takes two'
                found.append((name, number, function, key))
    return found


def test_the_two_languages_have_the_same_texts():
    pt, en = tables()['pt'], tables()['en']
    assert set(pt) - set(en) == set(), 'only in Portuguese'
    assert set(en) - set(pt) == set(), 'only in English'
    assert list(pt) == list(en), 'the same order in both, so that they can be read side by side'
    for key in pt:
        for text in (pt[key], en[key]):
            assert text.strip(), key
            assert '{' not in text.replace('{n}', '') and '}' not in text.replace('{n}', ''), f'{key}: only {{n}} is filled in'
        assert pt[key].count('{n}') == en[key].count('{n}') <= 1, f'{key}: {{n}} in one language only'
        assert pt[key].count('\n') == en[key].count('\n'), f'{key}: not the same line breaks'


def test_every_text_the_app_asks_for_is_in_the_table():
    pt = tables()['pt']
    calls = asked()
    assert len(calls) > 80                                  # the reading above found them
    for name, number, function, key in calls:
        assert key in pt, f'{name}:{number}: {function}("{key}") is not in {TEXTS}'
        # tx on a text with {n} would show "{n}" on the TV; txn on a text without it would lose the value
        assert ('{n}' in pt[key]) == (function == 'txn'), f'{name}:{number}: {function}("{key}")'
    assert set(pt) - {key for _, _, _, key in calls} == set(), 'texts nobody asks for'


def test_the_language_is_the_one_of_the_tv():
    text = read('components', TEXTS)
    assert 'function tx(key as String) as String' in text
    assert 'function txn(key as String, value as String) as String' in text
    assert 'CreateObject("roDeviceInfo").GetCurrentLocale()' in text
    assert 'if LCase(Left(locale, 2)) = "pt" then m.txTable = txPt() else m.txTable = txEn()' in text
    assert 'template.Replace("{n}", value)' in text
    # Portuguese is where Portuguese is, English where English is
    assert tables()['pt']['watch'] == 'Assistir' and tables()['en']['watch'] == 'Watch'


def test_no_text_is_left_outside_the_table():
    for name, component in ALL.items():
        for node in component['tree'].iter():
            assert not re.search(r'[^\W\d_]', node.get('text') or ''), \
                f'{name}.xml: text="{node.get("text")}" (set it in init, from {TEXTS})'
    keys = set(tables()['pt'])
    for name in SCRIPTS:
        if name == TEXTS:
            continue
        for number, line in enumerate(read('components', name).split('\n'), 1):
            code, quoted, _ = pieces(line)
            if code.strip().lower().startswith('print'):
                continue                                    # what the developer reads in the debug console
            for text in quoted:
                if text in keys or text in NOT_IN_THE_TABLE.get(name, ()):
                    continue
                sentence = re.search(r'[^\W\d_]{2,} +[^\W\d_]{2,}', text)      # two words in a row
                accent = re.search(r'[À-ÖØ-öø-ÿ]', text)
                assert not (sentence or accent or PORTUGUESE.search(text)), f'{name}:{number}: "{text}" belongs in {TEXTS}'


@pytest.mark.parametrize('name', sorted(ALL))
def test_the_scripts_of_a_component_fit_together(name):
    scripts = ALL[name]['scripts']
    assert len(scripts) == len(set(scripts))
    # the functions of all the scripts of a component live together: a name can only be there once
    where = {}
    for uri in scripts:
        for function in re.findall(r'(?im)^\s*(?:sub|function)\s+(\w+)\s*\(', code_of(read('components', uri))):
            assert function.lower() not in where, f'{name}: {function} is in {where[function.lower()]} and in {uri}'
            where[function.lower()] = uri
    # whoever asks for a text (util.brs does) brings the table along
    for uri in scripts:
        if uri != TEXTS and re.search(r'\btxn?\(', code_of(read('components', uri))):
            assert TEXTS in scripts, f'{name}.xml: {uri} asks for texts and {TEXTS} is not included'
    # a variable or a parameter with the name of a function hides the function from there on
    code = code_of(ALL[name]['code']).lower()
    variables = set(re.findall(r'(?m)(?:^|\bthen|\belse|:)[ \t]*([a-z_]\w*)[ \t]*=(?!=)', code))
    variables |= set(re.findall(r'(?m)^\s*for\s+(?:each\s+)?([a-z_]\w*)', code))
    for parameters in re.findall(r'(?m)^\s*(?:sub|function)\s+\w+\s*\(([^)]*)\)', code):
        variables |= {p.split()[0] for p in parameters.split(',') if p.strip()}
    assert variables & set(where) == set(), f'{name}: a variable with the name of a function'
