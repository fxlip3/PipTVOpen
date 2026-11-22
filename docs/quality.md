# Video quality settings

PipTV converts to H.264 8-bit (High profile, level 4.1; 4.2 above 31 fps; 5.1 above 1080p), the format every
Roku plays directly. The quality levels below were chosen by measurement, not by feel.

## How it was measured

Source: a 1080p Blu-ray anime episode in H.264 10-bit, with the styled subtitle burned in. Score: VMAF against
the source, frame by frame (aligned by frame index: `setpts=N/(24000/1001)/TB`, because MKV timestamps are
rounded to the millisecond and misalign the comparison). Machine: Ryzen 5 5600X, NVIDIA RTX 5060 Ti.

| Setting | Time per episode | Size per episode | VMAF mean | Worst 1% |
|---|---|---|---|---|
| NVENC `p7 hq cq23` | – | 965 MB | 97.69 | – |
| **NVENC `p7 hq cq26`** (standard) | **2.4 min** | **683 MB** | **97.24** | **94.44** |
| NVENC `p7 hq cq29` | – | 505 MB | 96.50 | – |
| x264 `medium crf18` (standard on CPU) | 6.8 min | 652 MB | 97.42 | 94.53 |
| x264 `slow crf18` | 9.2 min | ~625 MB | 97.4 | – |
| NVENC real-time CBR 20 Mbps (what on-the-fly transcoding does) | 1.6 min | ~3.8 GB | 98.3 | worst frame **50.9** |

Conclusions:

- At the same size, the graphics card and the CPU tie in quality; the card is almost 3x faster.
- `slow` gains nothing over `medium`.
- Real-time transcoding has momentary quality drops that pre-conversion does not. This is why PipTV converts
  beforehand and the TV only plays the finished file.
- In enlarged crops (signs, thin text, dark scenes) the standard settings were indistinguishable from the source.

## Levels

| Level | NVENC `-cq` | x264 `-crf` | AMF `-qp_p` | Quick Sync `-global_quality` |
|---|---|---|---|---|
| high | 23 | 16 | 20 | 20 |
| standard | 26 | 18 | 23 | 23 |
| compact | 29 | 21 | 26 | 26 |

**AMD (AMF) and Intel (Quick Sync) are not measured yet.** Their numbers are reasonable starting points and the
program shows them as "beta". If you have one of these cards and want to help, run the same comparison
(convert a few minutes at each level, compute VMAF against the source, note size and time) and open an issue
with the table.

## Other choices

- 4K is reduced to 1080p by default; HDR10/HLG becomes SDR (zscale + hable tone mapping), shrinking *before*
  tone mapping (several times faster, since there are 4x fewer pixels to tone-map).
- Audio in AAC, AC-3, E-AC-3 or MP3 is copied untouched; anything else (DTS, TrueHD, FLAC, Opus…) becomes AAC
  (192 kbps stereo, 384 kbps 5.1).
- More than one audio track → MKV output, because the Roku only switches audio in MKV. One track → MP4.
- Not tested with real material yet: PGS/VobSub (image) subtitles and the colour accuracy of real HDR sources.
