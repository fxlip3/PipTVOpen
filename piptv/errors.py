"""Turning what ffmpeg says when a conversion fails into a cause a person understands.

`explain` returns a code (the interface has a sentence for each) and keeps the technical text for the
"copy details" button.
"""
import re

_PATTERNS = [
    ('disk_full', r'No space left on device|not enough space on the disk|ENOSPC|Disk quota exceeded'),
    ('encoder_failed', r'OpenEncodeSessionEx failed|No capable devices found|Cannot load nvcuda|nvenc API version|'
                       r'Driver does not support|Failed to create .*(AMF|device context)|amfrt64\.dll|'
                       r'Error creating a MFX session|mfx implementation|InitializeEncoder failed|'
                       r'CreateComponent\(AMFVideoEncoder|out of memory \(\d+\)|Error while opening encoder'),
    ('input_missing', r'No such file or directory|The system cannot find the (file|path) specified'),
    ('permission', r'Permission denied|Access is denied|being used by another process'),
    ('path_too_long', r'File name too long|Filename too long|The filename or extension is too long'),
    ('input_corrupt', r'Invalid data found when processing input|moov atom not found|EBML header parsing failed|'
                      r'could not find codec parameters|Error opening input'),
    ('subtitle_failed', r'could not extract the subtitle|Unable to (open|parse) subtitle|Error initializing filters?'),
]


def explain(text: str) -> dict:
    """{'code': one of the codes above or 'unknown', 'detail': the last lines of the technical text}."""
    text = text or ''
    code = next((c for c, rx in _PATTERNS if re.search(rx, text, re.I)), 'unknown')
    lines = [line for line in text.strip().splitlines() if line.strip()]
    return {'code': code, 'detail': '\n'.join(lines[-12:])}
