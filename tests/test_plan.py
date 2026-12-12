"""What will be done with each video and why, where it goes, and the small pieces around a conversion."""
import os

import pytest

from piptv import converter, errors, naming, power
from piptv.converter import MediaItem, Options, SubtitleOption


def codes(plan):
    return [r['code'] for r in plan.reasons]


def fake(codec='h264', pix='yuv420p', width=1920, height=1080, level=41, transfer='', audio=None, subs=None,
         choice='none'):
    """A video described by hand, for the decisions that do not need a real file."""
    video = {'index': 0, 'codec_name': codec, 'pix_fmt': pix, 'width': width, 'height': height, 'level': level,
             'color_transfer': transfer, 'avg_frame_rate': '24/1'}
    audio = audio if audio is not None else [{'index': 1, 'codec_name': 'aac', 'channels': 2}]
    item = MediaItem('X:/video.mkv', 1500.0, video, audio, [SubtitleOption('none', 'No subtitles'), *(subs or [])], [])
    item.choice = choice
    return item


# ---------------------------------------------------------------- the plan

def test_styled_subtitle_means_burning_and_converting(tools, media):
    item = converter.probe(str(media / 'anime.mkv'), tools[1], ['pt'])
    plan = converter.plan(item, Options('out'), 'cpu')
    assert (plan.video, plan.subtitles, plan.container) == ('convert', 'burn', 'mkv')
    assert codes(plan) == ['video_bit_depth', 'sub_styled', 'audio_multi']
    assert plan.reasons[0]['bits'] == 10 and plan.reasons[2]['count'] == 2
    assert plan.seconds > 0 and plan.size > 0 and plan.speed_key == 'cpu:sd'


def test_ready_video_with_plain_subtitles_is_only_copied(tools, media):
    item = converter.probe(str(media / 'film.mkv'), tools[1], ['pt'])
    plan = converter.plan(item, Options('out'))
    assert (plan.video, plan.subtitles, plan.container) == ('copy', 'separate', 'mp4')
    assert codes(plan) == ['video_ready', 'sub_plain'] and plan.reasons[1]['count'] == 2
    assert plan.size == os.path.getsize(media / 'film.mkv') and plan.speed_key == 'copy'
    plain = converter.plan(converter.probe(str(media / 'plain.mp4'), tools[1]), Options('out'))
    assert codes(plain) == ['video_ready', 'sub_none'] and plain.subtitles == 'none'


def test_the_plan_follows_what_the_user_forces(tools, media):
    anime = converter.probe(str(media / 'anime.mkv'), tools[1], ['pt'])
    separate = converter.plan(anime, Options('out', mode='separate'))
    assert separate.video == 'convert' and separate.subtitles == 'separate'      # 10-bit: converted anyway
    assert codes(separate) == ['video_bit_depth', 'sub_separate_styled', 'audio_multi']
    film = converter.probe(str(media / 'film.mkv'), tools[1], ['pt'])
    burned = converter.plan(film, Options('out', mode='burn'))
    assert (burned.video, burned.subtitles) == ('convert', 'burn') and codes(burned) == ['sub_burn_plain']
    film.choice = 'none'
    nothing_to_burn = converter.plan(film, Options('out', mode='burn'))
    assert nothing_to_burn.video == 'copy'                                        # no subtitle picked: just copy
    assert converter.effective_mode(film, Options('out', mode='burn')) == 'separate'


@pytest.mark.parametrize('item, options, expected', [
    (fake(), Options('o'), []),
    (fake(codec='hevc', pix='yuv420p10le'), Options('o'), ['video_codec']),
    (fake(pix='yuv420p10le'), Options('o'), ['video_bit_depth']),
    (fake(pix='yuv444p'), Options('o'), ['video_format']),
    (fake(codec='hevc', pix='yuv420p10le', width=3840, height=2160, transfer='smpte2084'), Options('o'),
     ['video_codec', 'video_hdr', 'video_too_big']),
    (fake(width=3840, height=2160, level=51), Options('o'), ['video_too_big']),
    (fake(width=3840, height=2160, level=51), Options('o', resolution='original'), []),
    (fake(width=3840, height=2160, level=52), Options('o', resolution='original'), ['video_level']),
    (fake(level=50), Options('o'), ['video_level']),
    (fake(level=42), Options('o'), []),
])
def test_why_the_tv_cannot_play_a_video(item, options, expected):
    found = converter.incompatibilities(item, options)
    assert [f['code'] for f in found] == expected
    assert converter.video_compatible(item, options) == (not expected)


def test_audio_and_image_subtitle_reasons():
    dts = fake(audio=[{'index': 1, 'codec_name': 'dts', 'channels': 6}, {'index': 2, 'codec_name': 'aac', 'channels': 2}])
    assert codes(converter.plan(dts, Options('o'))) == ['video_ready', 'sub_none', 'audio_convert', 'audio_multi']
    pgs = SubtitleOption('s:3', 'x', 'image', 3, language='por')
    burned = converter.plan(fake(subs=[pgs], choice='s:3'), Options('o'))
    assert codes(burned) == ['sub_image'] and burned.video == 'convert'
    left_out = converter.plan(fake(subs=[pgs], choice='s:3'), Options('o', mode='separate'))
    assert codes(left_out) == ['video_ready', 'sub_image_left_out'] and left_out.subtitles == 'none'


def test_estimates_use_what_was_measured_on_this_computer():
    item = fake(pix='yuv420p10le')
    default = converter.plan(item, Options('o'), 'nvenc')
    assert default.seconds == pytest.approx(1500 / converter.SPEEDS['nvenc'])
    measured = converter.plan(item, Options('o'), 'nvenc', {'nvenc:hd': 5.0})
    assert measured.seconds == pytest.approx(300) and measured.speed_key == 'nvenc:hd'
    assert converter.plan(item, Options('o', quality='high'), 'cpu').size > default.size
    hdr = fake(codec='hevc', pix='yuv420p10le', width=3840, height=2160, transfer='smpte2084')
    assert converter.plan(hdr, Options('o'), 'nvenc').speed_key == 'nvenc:hdr'
    assert converter.plan(hdr, Options('o'), 'nvenc').seconds > default.seconds
    assert converter.plan(item, Options('o', test_duration=60), 'cpu').seconds < 60
    smaller = converter.plan(item, Options('o'), 'nvenc', {'size:standard': 0.5})
    assert smaller.size == pytest.approx(default.size / 2, rel=0.01)


# ---------------------------------------------------------------- file names

@pytest.mark.parametrize('name, kind, title, year, season, episode', [
    ('Lazy.Cat.S01E07.1080p.NF.WEB-DL.JPN.AAC2.0.H.264.MSubs-GRP.mkv', 'series', 'Lazy Cat', None, 1, 7),
    ('[Group] Some Show - 01 [1080p NF WEBRip HEVC AAC][MultiSub][3CC1BD3B].mkv', 'series', 'Some Show', None, None, 1),
    ('[Group] Some Show - S01E04 [WEB.1080p.AV1].mkv', 'series', 'Some Show', None, 1, 4),
    ('[Group] Another Show - 01v2 [346DABB1] [PT-BR].mkv', 'series', 'Another Show', None, None, 1),
    ('Show Name 2x05 Title.avi', 'series', 'Show Name', None, 2, 5),
    ('Show S2 - 05 [720p].mkv', 'series', 'Show', None, 2, 5),
    ('Mrs. Pebble S01E01 ep1.0_good.morning.mov.mkv', 'series', 'Mrs. Pebble', None, 1, 1),
    ('Night (2017) S03E08.mkv', 'series', 'Night', 2017, 3, 8),
    ('Some Movie 2021.mkv', 'movie', 'Some Movie', 2021, None, None),
    ('Garden Walker 2077 (2017) 1080p BluRay.mkv', 'movie', 'Garden Walker 2077', 2017, None, None),
    ('2031 (2009).mp4', 'movie', '2031', 2009, None, None),
    ('1923.2019.2160p.UHD.BluRay.x265.mkv', 'movie', '1923', 2019, None, None),
    ('Movie.Name.2019.1080p.BluRay.x264-GRP.mkv', 'movie', 'Movie Name', 2019, None, None),
    ('Minha viagem.mp4', 'movie', 'Minha viagem', None, None, None),
    ('Paper Boats 3.mkv', 'movie', 'Paper Boats 3', None, None, None),
    ('Um Filme - Dublado 1080p.mkv', 'movie', 'Um Filme', None, None, None),
    ('Converted Before [TV].mp4', 'movie', 'Converted Before', None, None, None),
])
def test_guessing_from_the_file_name(name, kind, title, year, season, episode):
    g = naming.guess('X:/Downloads/' + name, siblings=[])
    assert (g.kind, g.title, g.year, g.season, g.episode) == (kind, title, year, season, episode)


def test_numbered_files_are_a_series_only_with_company():
    alone = naming.guess('X:/Arc/[Fans][100-101] Arc 01 [720p][En Sub][1A2B3C4D].mkv', siblings=[])
    assert (alone.kind, alone.title) == ('movie', 'Arc 01')
    together = naming.guess('X:/Arc/[Fans][100-101] Arc 01 [720p][En Sub][1A2B3C4D].mkv', siblings=['Arc 02', 'Arc 03'])
    assert (together.kind, together.title, together.episode) == ('series', 'Arc', 1)
    by_folder = naming.guess('X:/My Show (2020) [1080p]/01 - Pilot.mkv', siblings=['02 - Second', '03'])
    assert (by_folder.kind, by_folder.title, by_folder.episode) == ('series', 'My Show', 1)
    from_folder = naming.guess('X:/Home Videos/Episodio 5.mp4', siblings=[])
    assert (from_folder.kind, from_folder.title, from_folder.episode) == ('series', 'Home Videos', 5)


def test_siblings_are_read_from_the_disk(tmp_path):
    for n in ('Arc 01.mkv', 'Arc 02.mkv', 'notes.txt'):
        (tmp_path / n).write_bytes(b'')
    assert naming.guess(str(tmp_path / 'Arc 01.mkv')).kind == 'series'
    (tmp_path / 'Arc 02.mkv').unlink()
    assert naming.guess(str(tmp_path / 'Arc 01.mkv')).kind == 'movie'


def test_library_folders():
    join = os.path.join
    assert naming.destination('L', 'movie', 'Alien: Covenant', 2017) == join('L', 'Alien - Covenant (2017)')
    assert naming.destination('L', 'movie', 'No Year') == join('L', 'No Year')
    assert naming.destination('L', 'series', 'Dark', 2017, None, 'pt-BR') == join('L', 'Dark')
    assert naming.destination('L', 'series', 'Dark', None, 1, 'pt-BR') == join('L', 'Dark')
    assert naming.destination('L', 'series', 'Dark', None, 3, 'pt-BR') == join('L', 'Dark', 'Temporada 3')
    assert naming.destination('L', 'series', 'Dark', None, 3, 'en-US') == join('L', 'Dark', 'Season 3')
    assert naming.destination('L', 'series', 'Dark', None, 0, 'en') == join('L', 'Dark', 'Specials')
    assert naming.destination('L', 'other', 'Férias 2019', 2019, 2) == join('L', 'Férias 2019')
    assert naming.safe_folder_name('What? <Why> "Now"/Then|. ') == 'What Why Now Then'
    assert naming.safe_folder_name('CON') == 'CON_' and naming.safe_folder_name(' .. ') == 'PipTV'


# ---------------------------------------------------------------- causes of failure

@pytest.mark.parametrize('text, code', [
    ('av_interleaved_write_frame(): No space left on device', 'disk_full'),
    ('[h264_nvenc @ 000001] OpenEncodeSessionEx failed: out of memory (10)\nError while opening encoder', 'encoder_failed'),
    ('[AMF @ 0001] DLL amfrt64.dll failed to open', 'encoder_failed'),
    ('[h264_qsv @ 0002] Error creating a MFX session: -9.', 'encoder_failed'),
    ('X:/gone.mkv: No such file or directory', 'input_missing'),
    ('out.mp4.partial: Permission denied', 'permission'),
    ('[matroska @ 01] EBML header parsing failed\nvideo.mkv: Invalid data found when processing input', 'input_corrupt'),
    ('could not extract the subtitle: Stream map matches no streams', 'subtitle_failed'),
    ('something nobody has seen before', 'unknown'),
    ('', 'unknown'),
])
def test_ffmpeg_failures_get_a_cause(text, code):
    assert errors.explain(text)['code'] == code


def test_the_technical_text_is_kept_short():
    detail = errors.explain('\n'.join(f'line {i}' for i in range(40)))['detail']
    assert detail.splitlines()[0] == 'line 28' and detail.splitlines()[-1] == 'line 39'


# ---------------------------------------------------------------- staying awake

def test_keep_awake_asks_only_when_something_changes():
    calls = []
    awake = power.KeepAwake(call=calls.append)
    awake.set(True)
    awake.set(True)
    awake.set(False)
    awake.set(True)
    awake.close()
    assert calls == [True, False, True, False]            # the last one releases the system on the way out
    assert awake.awake is False


@pytest.mark.skipif(os.name != 'nt', reason='Windows only')
def test_windows_accepts_the_request():
    assert power._windows_call(True) and power._windows_call(False)
