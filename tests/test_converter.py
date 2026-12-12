"""The converter: encoder choice, the decisions it makes about each video and real (tiny) conversions."""
import json
import os
import subprocess

import pytest

from piptv import config, converter, encoders


def streams(tools, path):
    r = subprocess.run([tools[1], '-v', 'error', '-print_format', 'json', '-show_streams', '-show_chapters', path],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    return json.loads(r.stdout)


# ---------------------------------------------------------------- encoders

@pytest.mark.parametrize('encoder, codec', encoders.CODEC.items())
def test_every_encoder_has_arguments_for_every_quality(encoder, codec):
    for quality in encoders.QUALITY:
        args = encoders.video_args(encoder, quality)
        assert args[:2] == ['-c:v', codec]
        assert len(args) % 2 == 0


def test_nvenc_and_x264_keep_the_measured_settings():
    assert encoders.video_args('nvenc', 'standard') == [
        '-c:v', 'h264_nvenc', '-preset', 'p7', '-tune', 'hq', '-rc', 'vbr', '-cq', '26', '-b:v', '0',
        '-maxrate', '40M', '-bufsize', '60M', '-spatial-aq', '1', '-temporal-aq', '1', '-rc-lookahead', '32', '-bf', '3']
    assert encoders.video_args('cpu', 'standard') == [
        '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-maxrate', '40M', '-bufsize', '60M']
    assert [encoders.QUALITY[q]['nvenc'] for q in ('high', 'standard', 'compact')] == [23, 26, 29]
    assert [encoders.QUALITY[q]['cpu'] for q in ('high', 'standard', 'compact')] == [16, 18, 21]


def test_automatic_choice_prefers_the_graphics_card():
    assert encoders.resolve('auto', 'ffmpeg', ['nvenc', 'cpu']) == 'nvenc'
    assert encoders.resolve('auto', 'ffmpeg', ['amf', 'cpu']) == 'amf'
    assert encoders.resolve('auto', 'ffmpeg', ['amf', 'qsv', 'cpu']) == 'amf'
    assert encoders.resolve('auto', 'ffmpeg', ['qsv', 'cpu']) == 'qsv'
    assert encoders.resolve('auto', 'ffmpeg', ['cpu']) == 'cpu'
    assert encoders.resolve('auto', 'ffmpeg', []) == 'cpu'


def test_an_encoder_that_does_not_work_here_falls_back_to_the_cpu():
    assert encoders.resolve('amf', 'ffmpeg', ['nvenc', 'cpu']) == 'cpu'
    assert encoders.resolve('nvenc', 'ffmpeg', ['nvenc', 'cpu']) == 'nvenc'
    assert encoders.resolve('cpu', 'ffmpeg', ['nvenc']) == 'cpu'
    with pytest.raises(ValueError):
        encoders.resolve('vp9', 'ffmpeg', ['cpu'])


def test_detection_is_done_once_and_remembered(monkeypatch):
    calls = []
    monkeypatch.setattr(encoders, 'works', lambda e, ffmpeg: calls.append(e) or e in ('amf', 'cpu'))
    assert encoders.detect('ffmpeg.exe') == ['amf', 'cpu']
    assert encoders.detect('ffmpeg.exe') == ['amf', 'cpu']
    assert calls == list(encoders.ORDER)                           # tested once
    assert config.load()['encoders'] == {'ffmpeg': 'ffmpeg.exe', 'available': ['amf', 'cpu']}
    encoders.detect('other-ffmpeg.exe')                             # another ffmpeg: test again
    assert len(calls) == 2 * len(encoders.ORDER)
    encoders.detect('other-ffmpeg.exe', refresh=True)
    assert len(calls) == 3 * len(encoders.ORDER)


def test_hardware_decoding_matches_the_encoder():
    assert encoders.hwaccel_args('nvenc', 'hevc') == ['-hwaccel', 'cuda']
    assert encoders.hwaccel_args('amf', 'hevc') == ['-hwaccel', 'd3d11va']
    assert encoders.hwaccel_args('qsv', 'av1') == ['-hwaccel', 'd3d11va']
    assert encoders.hwaccel_args('cpu', 'hevc') == []
    assert encoders.hwaccel_args('nvenc', 'h264') == []


def test_the_cpu_encoder_really_works(tools):
    assert encoders.works('cpu', tools[0])


# ---------------------------------------------------------------- decisions

def test_probe_of_a_styled_anime_episode(tools, media):
    item = converter.probe(str(media / 'anime.mkv'), tools[1], ['pt'])
    assert item.video_summary().endswith('10-bit H264')
    assert len(item.audio) == 2 and item.attachments == []
    option = item.option()
    assert option.kind == 'ass' and option.preferred and option.language == 'por'
    options = converter.Options(str(media))
    assert converter.effective_mode(item, options) == 'burn'
    assert not converter.video_compatible(item, options)            # 10-bit: the Roku cannot play it
    assert converter.output_container(item) == 'mkv'                # two audio tracks
    assert converter.output_path(item, str(media)).endswith('anime [TV].mkv')


def test_attached_fonts_are_saved_under_names_of_ours(tools, media, tmp_path):
    """The name written inside the MKV could point outside the folder: it is never used."""
    font = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'roku-app', 'fonts',
                        'Manrope-Bold.ttf')
    video = tmp_path / 'with fonts.mkv'
    r = subprocess.run([tools[0], '-v', 'error', '-y', '-i', str(media / 'anime.mkv'), '-map', '0', '-c', 'copy',
                        '-attach', font, '-metadata:s:t', 'mimetype=font/ttf',
                        '-metadata:s:t', 'filename=..' + chr(92) + '..' + chr(92) + 'escaped.ttf', str(video)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    item = converter.probe(str(video), tools[1], ['pt'])
    assert len(item.attachments) == 1
    work = tmp_path / 'work'
    work.mkdir()
    converter._prepare_subtitle(item, item.option(), str(work), tools[0])
    fonts = os.listdir(work / 'fonts')
    assert fonts == [f'font{item.attachments[0]}.ttf']
    assert os.path.getsize(work / 'fonts' / fonts[0]) == os.path.getsize(font)
    assert not any(p.name == 'escaped.ttf' for p in tmp_path.rglob('*'))


def test_probe_prefers_the_external_subtitle_in_the_users_language(tools, media):
    item = converter.probe(str(media / 'film.mkv'), tools[1], ['pt'])
    by_language = {o.language: o for o in item.subtitles if o.path}
    assert set(by_language) == {'por', 'eng'}
    assert item.choice == by_language['por'].key
    english = converter.probe(str(media / 'film.mkv'), tools[1], ['en'])
    assert english.option().language == 'eng'
    options = converter.Options(str(media))
    assert converter.effective_mode(item, options) == 'separate'
    assert converter.video_compatible(item, options)
    assert converter.output_container(item) == 'mp4'


def test_plain_video_without_subtitles(tools, media):
    item = converter.probe(str(media / 'plain.mp4'), tools[1])
    assert item.choice == 'none' and [o.key for o in item.subtitles] == ['none']
    assert converter.effective_mode(item, converter.Options('x')) == 'separate'


def test_list_videos_skips_converted_files_and_other_things(media, tmp_path):
    (tmp_path / 'a.mkv').write_bytes(b'')
    (tmp_path / 'a [TV].mp4').write_bytes(b'')
    (tmp_path / 'notes.txt').write_bytes(b'')
    (tmp_path / 'sub').mkdir()
    (tmp_path / 'sub' / 'b.MP4').write_bytes(b'')
    found = converter.list_videos([str(tmp_path), str(tmp_path / 'a.mkv')])
    assert [os.path.basename(f) for f in found] == ['a.mkv', 'b.MP4']


def test_command_for_each_encoder(tools, media):
    item = converter.probe(str(media / 'anime.mkv'), tools[1], ['pt'])
    for encoder, codec in encoders.CODEC.items():
        cmd = converter.build_command(item, item.option(), 'sub.ass', converter.Options('out'), 'ffmpeg', 'out.mkv',
                                      encoder)
        assert cmd[cmd.index('-c:v') + 1] == codec
        assert cmd[cmd.index('-level:v') + 1] == '4.1'
        assert 'subtitles=sub.ass:fontsdir=fonts' in cmd[cmd.index('-filter_complex') + 1]
        assert cmd[-3:] == ['-f', 'matroska', 'out.mkv']


def test_compatible_video_is_copied_in_separate_mode(tools, media):
    item = converter.probe(str(media / 'film.mkv'), tools[1], ['pt'])
    cmd = converter.build_separate_command(item, converter.Options('out'), 'ffmpeg', 'out.mp4')
    assert cmd[cmd.index('-c:v') + 1] == 'copy'
    assert '+faststart' in cmd


# ---------------------------------------------------------------- real conversions

def test_burning_a_styled_subtitle(tools, media, tmp_path):
    item = converter.probe(str(media / 'anime.mkv'), tools[1], ['pt'])
    seen = []
    result = converter.convert(item, converter.Options(str(tmp_path), encoder='cpu'), tools[0],
                               on_progress=lambda frac, speed: seen.append(frac))
    assert result.status == 'ok', result.message
    assert result.message == str(tmp_path / 'anime [TV].mkv')
    info = streams(tools, result.message)
    video = [s for s in info['streams'] if s['codec_type'] == 'video'][0]
    assert video['codec_name'] == 'h264' and video['pix_fmt'] == 'yuv420p' and video['profile'] == 'High'
    assert [s['tags']['language'] for s in info['streams'] if s['codec_type'] == 'audio'] == ['jpn', 'por']
    assert not [s for s in info['streams'] if s['codec_type'] == 'subtitle']      # it is in the picture now
    assert [c['tags']['title'] for c in info['chapters']] == ['OP', 'Episode', 'ED']
    assert (tmp_path / 'anime [TV].jpg').exists()                                 # clean frame for covers
    assert seen and seen[-1] == 1.0
    assert not list(tmp_path.glob('*.partial'))
    again = converter.convert(item, converter.Options(str(tmp_path), encoder='cpu'), tools[0])
    assert again.status == 'skipped'


def test_separate_subtitles(tools, media, tmp_path):
    item = converter.probe(str(media / 'film.mkv'), tools[1], ['pt'])
    result = converter.convert(item, converter.Options(str(tmp_path)), tools[0])
    assert result.status == 'ok', result.message
    assert result.message.endswith('film [TV].mp4')
    assert sorted(p.name for p in tmp_path.glob('*.srt')) == ['film [TV].eng.srt', 'film [TV].por.srt']
    portuguese = (tmp_path / 'film [TV].por.srt').read_text(encoding='utf-8')
    assert 'font' not in portuguese and '<i>' in portuguese and 'você' in portuguese


def test_failed_conversion_leaves_nothing_behind(tools, media, tmp_path):
    item = converter.probe(str(media / 'anime.mkv'), tools[1], ['pt'])
    item.video = dict(item.video, index=9)                                        # a stream that does not exist
    result = converter.convert(item, converter.Options(str(tmp_path), encoder='cpu'), tools[0])
    assert result.status == 'error' and result.message
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(os.name != 'nt', reason='Windows process families')
def test_pause_and_stop_reach_a_program_started_by_a_launcher(tmp_path):
    """Chocolatey and Scoop put a launcher on the PATH that starts the real ffmpeg as its child: pausing and
    stopping must reach that child too (seen on the GitHub test machine)."""
    import subprocess
    import sys
    import time

    from piptv import ffmpeg as ff
    mark = tmp_path / 'still writing.txt'
    worker = ("import time, sys\nwhile True:\n    open(sys.argv[1], 'a').write('x')\n    time.sleep(0.05)\n")
    launcher = f"import subprocess, sys; subprocess.call([sys.executable, '-c', {worker!r}, sys.argv[1]])"
    proc = subprocess.Popen([sys.executable, '-c', launcher, str(mark)], creationflags=ff.NO_WINDOW)
    try:
        deadline = time.time() + 20
        while (not mark.exists() or mark.stat().st_size < 5) and time.time() < deadline:
            time.sleep(0.05)
        assert ff.suspend(proc)
        time.sleep(0.3)
        frozen = mark.stat().st_size
        time.sleep(0.6)
        assert mark.stat().st_size == frozen                       # the child is frozen too
        assert ff.resume(proc)
        deadline = time.time() + 10
        while mark.stat().st_size == frozen and time.time() < deadline:
            time.sleep(0.05)
        assert mark.stat().st_size > frozen
        ff.kill(proc)
        proc.wait(10)
        time.sleep(0.5)
        ended = mark.stat().st_size
        time.sleep(0.6)
        assert mark.stat().st_size == ended                        # and it ended with its launcher
    finally:
        ff.kill(proc)


# ---------------------------------------------------------------- ASS without styling

PLAIN_ASS = """[Script Info]
ScriptType: v4.00+

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,20,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,1,0,2,10,10,10,1
Style: Italics,Arial,20,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,1,0,0,100,100,0,0,1,1,0,2,10,10,10,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.20,0:00:01.50,Default,Ana,0,0,0,,Olá, você está aí?
Dialogue: 0,0:00:01.60,0:00:03.00,Default,,0,0,0,,Não, isso não é {\\i1}muito{\\i0} bom,\\Nmas tudo bem.
Dialogue: 0,0:00:03.10,0:00:04.00,Italics,,0,0,0,,{\\an8}(lá em cima){nota do tradutor: piada}
"""


def _with(line):
    return PLAIN_ASS + line + '\n'


def test_an_ass_subtitle_with_only_dialogue_is_plain():
    assert converter.ass_is_plain(PLAIN_ASS)
    for styled in (r'{\pos(160,30)}PLACA', r'{\fad(200,200)}Some', r'{\c&H00FFFF&}Amarelo', r'{\k20}ka{\k20}ra',
                   r'{\p1}m 0 0 l 10 10{\p0}', r'{\fnComic Sans}Outra fonte', r'{\move(0,0,10,10)}Anda'):
        assert not converter.ass_is_plain(_with(f'Dialogue: 0,0:00:05.00,0:00:06.00,Default,,0,0,0,,{styled}')), styled
    assert not converter.ass_is_plain(_with('Dialogue: 0,0:00:05.00,0:00:06.00,Default,,0,0,0,Karaoke,la la'))
    many = ''.join(f'Dialogue: 0,0:00:05.00,0:00:06.00,Style{n},,0,0,0,,linha\n' for n in range(3))
    assert not converter.ass_is_plain(PLAIN_ASS + many)                      # typeset episodes use many styles
    assert not converter.ass_is_plain(PLAIN_ASS.split('[Events]')[0])        # nothing to judge by: burn it


def test_a_video_with_a_plain_ass_track_keeps_it_separate(tools, media, tmp_path):
    """Nothing in it the Roku cannot show: no need to re-encode the whole video to burn it in."""
    (tmp_path / 'plain.ass').write_text(PLAIN_ASS, encoding='utf-8')
    video = tmp_path / 'show.mkv'
    r = subprocess.run([tools[0], '-v', 'error', '-y', '-f', 'lavfi', '-i', 'color=c=black:s=320x180:d=5:r=24',
                        '-i', str(tmp_path / 'plain.ass'), '-map', '0:v', '-map', '1:s', '-c:v', 'libx264',
                        '-pix_fmt', 'yuv420p', '-c:s', 'ass', '-metadata:s:s:0', 'language=por', str(video)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    item = converter.probe(str(video), tools[1], ['pt'])
    option = item.option()
    assert option.kind == 'text' and option.codec == 'ASS'
    options = converter.Options(str(tmp_path))
    assert converter.effective_mode(item, options) == 'separate'
    assert converter.video_compatible(item, options)                        # so it is only copied
    # the same subtitle as a file next to the video
    plain = tmp_path / 'film.mkv'
    plain.write_bytes(video.read_bytes())
    (tmp_path / 'film.pt-BR.ass').write_text(PLAIN_ASS, encoding='utf-8')
    item = converter.probe(str(plain), tools[1], ['pt'])
    assert item.option().key.startswith('ext:') and item.option().kind == 'text'
    # and a styled one still goes into the picture
    styled = converter.probe(str(media / 'anime.mkv'), tools[1], ['pt'])
    assert styled.option().kind == 'ass' and converter.effective_mode(styled, options) == 'burn'
