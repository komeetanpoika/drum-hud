# Drum HUD

Play along to any song on an electronic drum kit. The HUD listens to the music, works out the drum part, and scrolls it towards you in time with what you hear.

![Notes approaching the hit-line](docs/screenshot.png)

Built for an Alesis Nitro on Linux with PipeWire, with music from YouTube Music in Firefox.

## How it works

1. The music is sent to a hidden output and played back 8.5 seconds later. The HUD hears it straight away, so it can look ahead. Your own drums are not delayed.
2. [HTDemucs](https://github.com/adefossez/demucs) pulls the drums out of the song, and the MDX23C DrumSep model splits them into kick, snare, toms, hi-hat, ride and crash. Each moment is analysed in four overlapping windows.
3. A small classifier decides which candidate hits are real.
4. Your hits come in over MIDI and are scored against the notes.

The kit's own sound comes from [Hydrogen](http://hydrogen-music.org), using its rock kit remapped to the Nitro's notes.

## Requirements

- Linux with PipeWire, Flatpak and RealtimeKit
- An NVIDIA graphics card with about 2 GB of free memory
- Python 3 with `venv`, plus `pactl`, `parec`, `pw-loopback`, `aseqdump` and `busctl`
- An Alesis Nitro over USB. For another kit, change the notes in `PADS` (`hud.py`) and `NOTES` (`make_kit.py`), and the device name "Alesis Nitro".

## Install

```
./install.sh
```

This downloads a few GB (PyTorch and the models), installs Hydrogen for your user if it is missing, and adds **Nitro Drums** and **Drum HUD** to the app menu.

## Play

Connect the kit, open **Nitro Drums**, then **Drum HUD**, and play something in YouTube Music. Hit each note when it fills its ring on the white line.

| Key | |
|---|---|
| `1` `2` `3` | Level: kick, snare and crash / plus toms and a simplified hi-hat and ride / everything |
| `A` | Fit the timing to your playing (after 8 hits) |
| `[` `]` | Shift the timing by 10 ms |
| `R` | Reset the score |
| `Esc` | Quit; the music goes back to normal |

Options for `hud.py`: `--all-tabs` follows all Firefox sound, `--app NAME` follows another player, `--out SINK` picks the output.

## Accuracy

Measured on the 23 songs of [MDB Drums](https://github.com/CarlSouthall/MDBDrums), each judged by a classifier trained without that song:

| | Shown notes that are right | Real hits found |
|---|---|---|
| Kick | 96% | 91% |
| Snare | 95% | 61% |
| Toms | 94% | 33% |
| Hi-hat | 91% | 67% |
| Ride | 75% | 41% |
| Crash | 80% | 26% |
| **Overall** | **94%** | **67%** |

Overall counts hi-hat and ride as one, as the game does. It is tuned to show few wrong notes rather than to catch every soft one.

## Licence

The code is under the [MIT licence](LICENSE). The trained classifier, `models/judge.pkl.gz`, is not: it is for non-commercial use only, because of the data it was trained on (see below).

## Credits and third-party licences

- `mdx23c.py` is from [Music-Source-Separation-Training](https://github.com/ZFTurbo/Music-Source-Separation-Training) by Roman Solovyev, MIT licence (text in the file).
- The DrumSep model is by aufr33 and jarredou. It is downloaded by the installer and not included here; one listing gives its licence as CC BY-NC-SA 4.0.
- `models/judge.pkl.gz` was trained on MDB Drums (Southall, Wu, Lerch, Hockman, 2017), which is CC BY-NC-SA 4.0: non-commercial use only. It is a Python pickle, so only load a copy you trust.
