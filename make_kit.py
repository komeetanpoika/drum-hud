"""Makes the NitroRock kit: Hydrogen's GMRockKit remapped to the notes an Alesis Nitro sends.

Also writes a low-latency Hydrogen config, unless you already have one.
"""
import os, re, subprocess, sys

APP = "org.hydrogenmusic.Hydrogen"
NOTES = {"Tom 1": 48, "Tom 2": 45, "Floor Tom": 43, "Hat Semi-Open": 23}
HATS = {"Hat Closed", "Hat Pedal", "Hat Open", "Hat Semi-Open"}      # closing the hat cuts the open sound
CONFIG = [("<audio_driver>Auto<", "<audio_driver>JACK<"), ("<buffer_size>1024<", "<buffer_size>256<"),
          ("<samplerate>44100<", "<samplerate>48000<"), ("<port_name>None<", "<port_name>Alesis Nitro MIDI 1<"),
          ("<ignore_note_off>false<", "<ignore_note_off>true<"), ("<fixed_mapping>false<", "<fixed_mapping>true<"),
          ("<jack_transport_mode>USE_JACK_TRANSPORT<", "<jack_transport_mode>NO_JACK_TRANSPORT<")]


def remap(m):
    block = m.group(0)
    name = re.search("<name>(.*?)</name>", block).group(1)
    if name in NOTES:
        block = re.sub(r"<midiOutNote>\d+<", f"<midiOutNote>{NOTES[name]}<", block)
    if name in HATS:
        block = re.sub(r"<muteGroup>-?\d+<", "<muteGroup>1<", block)
    return block


def main():
    home = sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser("~/.hydrogen")
    kit, conf = os.path.join(home, "data/drumkits/NitroRock"), os.path.join(home, "hydrogen.conf")
    if os.path.exists(kit):
        print("kit already there:", kit)
    else:
        os.makedirs(kit)
        subprocess.run(["flatpak", "run", "--command=sh", APP, "-c",
                        'cp -r /app/share/hydrogen/data/drumkits/GMRockKit/. "$1"/ && chmod -R u+w "$1"', "sh", kit], check=True)
        path = os.path.join(kit, "drumkit.xml")
        xml = open(path, encoding="utf-8").read().replace("<name>GMRockKit</name>", "<name>NitroRock</name>", 1)
        open(path, "w", encoding="utf-8").write(re.sub(r"<instrument>.*?</instrument>", remap, xml, flags=re.S))
        print("made", kit)
    if os.path.exists(conf):
        print("left your Hydrogen config alone:", conf)
    else:
        text = subprocess.run(["flatpak", "run", "--command=cat", APP, "/app/share/hydrogen/data/hydrogen.default.conf"],
                              capture_output=True, text=True, check=True).stdout
        for a, b in CONFIG:
            text = text.replace(a, b, 1)
        open(conf, "w", encoding="utf-8").write(text)
        print("made", conf)


if __name__ == "__main__":
    main()
