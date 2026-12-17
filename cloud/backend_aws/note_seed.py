# a vault that shows everything web-note has, made through the apis of the service (so it
# is what a page would have made): what local_serve.py --seed starts with.
#
#   seed(api, upload, pick_list=()) -> { vaultId, ... }
#     api(api_name, **params) -> data  one api of the space, refused = raised
#     upload(url, header_by_name, data)  the bytes of an asset PUT to the address assetCreate answered
#     pick_list                         the packages of components the vault picks
#
# the vault: topics in a tree, a timeline, notes whose texts name each other, a picture two
# notes show, side topics, a relationship a person made with JSON on its edges, a note
# bound to a version of its topic, a note with several versions, things in the trash.
#
# standalone: the standard library.

import struct
import zlib

VAULT_NAME = "Sample vault"
DAY_MS = 86400000


def png_build(width=360, height=180):
    """a small picture: field lines over a gradient, as a png (no library)."""
    row_list = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            wave = ((x * 5 + (y - height // 2) ** 2 // 9) % 48) < 3
            base = (38 + x * 60 // width, 66 + y * 70 // height, 148 + x * 70 // width)
            row.extend((236, 240, 250) if wave else base)
        row_list.append(bytes(row))

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"".join(row_list), 9)) + chunk(b"IEND", b"")


def seed(api, upload, pick_list=(), time_ms=0):
    vault = api("vaultCreate", name=VAULT_NAME, says="a vault that shows what web-note has")["vault"]
    vault_id = vault["vaultId"]

    def ask(api_name, **params):
        return api(api_name, vaultId=vault_id, **params)

    def topic(name, container_id=None, **more):
        return ask("topicCreate", name=name, containerId=container_id, **more)["node"]["nodeId"]

    def note(name, topic_id, text="", **more):
        return ask("noteCreate", name=name, topicId=topic_id, text=text, **more)["node"]["nodeId"]

    def asset(note_id, name, data, mime="image/png", **more):
        made = ask("assetCreate", noteId=note_id, name=name, mime=mime, size=len(data))
        upload(made["upload"]["url"], made["upload"]["headerByName"], data)
        return ask("assetCommit", assetId=made["node"]["nodeId"], **more)["node"]["nodeId"]

    # ---- topics: a tree, and a timeline
    physics = topic("Physics", says="how things move, and why")
    em = topic("Electromagnetism", physics, says="fields, charges and light")
    optics = topic("Optics", physics, says="light as rays and as waves")
    mathematics = topic("Mathematics", says="the language of the rest")
    calculus = topic("Calculus", mathematics, says="change and accumulation")
    reading = topic("Reading list", says="what to read again", meta={"owner": "me"})
    journal = topic("Journal", says="one entry a day, the newest first", order={"by": "time", "isDescending": True})

    # ---- notes: made first, their texts written once the ids they name are known
    vector = note("Vector calculus", calculus, "# Vector calculus\n\nGradient, divergence and curl.\n", meta={"status": "stable"})
    maxwell = note("Maxwell's equations", em, "# Maxwell's equations\n\nA first draft.\n", meta={"status": "draft", "source": "lecture 12"})
    snell = note("Snell's law", optics, "# Snell's law\n\nTo be written.\n")
    picture = png_build()
    field = asset(maxwell, "field-lines.png", picture, width=360, height=180)
    ask("noteSave", isNewVersion=True, noteId=maxwell, versionBase=1, text=(
        "# Maxwell's equations\n\n"
        "Four equations say how electric and magnetic fields are made and how they change. "
        f"They are written with the operators of [Vector calculus](note:{vector}).\n\n"
        f"![Field lines around two charges](asset:{field})\n\n"
        "| law | says |\n| --- | --- |\n| Gauss | charges are the sources of the electric field |\n| Faraday | a changing magnetic field makes an electric one |\n\n"
        "In a vacuum, with $c = 1/\\sqrt{\\mu_0 \\varepsilon_0}$:\n\n"
        "$$\n\\nabla \\times \\mathbf{E} = -\\frac{\\partial \\mathbf{B}}{\\partial t}\n$$\n\n"
        "- [x] write the four equations\n- [ ] add the integral forms\n"
    ))
    ask("noteSave", isNewVersion=True, noteId=maxwell, versionBase=2, name="Maxwell's equations", meta={"status": "reviewed", "source": "lecture 12", "tags": ["field", "wave"]})
    ask("noteSave", isNewVersion=True, noteId=snell, versionBase=1, text=(
        "# Snell's law\n\n"
        f"Where light passes from one medium into another it bends. It follows from [Maxwell's equations](note:{maxwell}), "
        f"within [Optics](topic:{optics}).\n\n"
        "```python\nimport math\n\ndef refract(angle, n1, n2):\n    return math.asin(n1 * math.sin(angle) / n2)\n```\n\n"
        f"The same picture as in the note it builds on:\n\n![Field lines](asset:{field})\n"
    ))
    welcome = note("Welcome", None, (
        "# Welcome\n\n"
        "This vault shows what web-note has. Notes are gathered under **topics** instead of folders:\n\n"
        f"- [Physics](topic:{physics}) holds [Electromagnetism](topic:{em}) and [Optics](topic:{optics})\n"
        f"- [Journal](topic:{journal}) is a timeline: its entries stand by their day\n"
        f"- [Reading list](topic:{reading}) collects notes that live elsewhere\n\n"
        f"Start with [Maxwell's equations](note:{maxwell}): it has three versions, a picture and a table.\n"
    ))

    # ---- a timeline: each entry stands by the day it is about
    base = int(time_ms or 0)
    entry_list = [
        note(f"{label}", journal, f"# {label}\n\n{text}\n", data={"timeMs": base - days * DAY_MS})
        for label, days, text in (("Reading Faraday", 3, "His notebooks have no formula in them."), ("A walk by the canal", 2, "Light on water: all of optics at once."), ("Lecture 12", 1, "The displacement current, at last."))
    ]

    # ---- side topics, a relationship a person made, JSON on its edges
    ask("edgePut", srcId=reading, relId="COLLECT", dstId=maxwell, data={"why": "read again before the exam"})
    ask("edgePut", srcId=reading, relId="COLLECT", dstId=optics, data={"why": "the whole topic"})
    builds_on = ask("relCreate", name="builds on", nameInverse="is the basis of", says="what must be understood first", srcKindList=["topic", "note"], dstKindList=["topic", "note"], color="#b45309")["node"]["nodeId"]
    ask("edgePut", srcId=em, relId=builds_on, dstId=calculus, data={"since": 1865, "strength": "strong"})
    ask("edgePut", srcId=optics, relId=builds_on, dstId=em, data={"note": "light is a wave of the field"})
    ask("edgePut", srcId=snell, relId=builds_on, dstId=maxwell, data={"derivation": "boundary conditions"})

    # ---- a note bound to a version of its topic: the topic changed since, the note stays at version 1
    ask("nodeSet", nodeId=calculus, name="Calculus", content={"says": "change and accumulation, in one and in several variables"})
    ask("edgeSet", srcId=calculus, relId="CONTAIN", dstId=vector, bind={"src": 1})

    # ---- the trash: a note removed with its picture, and a picture taken out of a note
    draft = note("Old draft", em, "# Old draft\n\nSuperseded.\n")
    asset(draft, "sketch.png", png_build(120, 60), width=120, height=60)
    ask("nodeRemove", nodeId=draft)
    spare = asset(snell, "prism.png", png_build(160, 90), width=160, height=90)
    ask("noteSave", isNewVersion=True, noteId=snell, versionBase=2, assetTrashList=[spare])

    if pick_list:
        ask("vaultSet", setting={"compPickList": [dict(pick) for pick in pick_list]})
    return {"vaultId": vault_id, "noteIdWelcome": welcome, "noteIdMaxwell": maxwell, "entryCount": len(entry_list), "seq": ask("vaultGet")["seq"]}
