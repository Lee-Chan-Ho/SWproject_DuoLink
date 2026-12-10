"""Keep every matching-age WAV and label in separate lossless ZIPs."""

import argparse
from collections import Counter
from copy import copy
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import struct
from zipfile import ZipFile

from aihub542 import inside_lab, write_json
from select_aihub542_zip import index


LOCAL_HEADER = struct.Struct("<4s5H3I2H")
BUFFER = 1024 * 1024


def seek_payload(stream, member):
    stream.seek(member.header_offset)
    fields = LOCAL_HEADER.unpack(stream.read(LOCAL_HEADER.size))
    if fields[0] != b"PK\x03\x04" or fields[2] & 1 or fields[3] != member.compress_type:
        raise ValueError(f"Unsupported local ZIP header: {member.filename}")
    stream.seek(fields[-2] + fields[-1], 1)


def hash_payload(stream, size, digest, output=None):
    while size:
        chunk = stream.read(min(size, BUFFER))
        if not chunk:
            raise ValueError("Truncated compressed member")
        digest.update(chunk)
        if output is not None:
            output.write(chunk)
        size -= len(chunk)


def copy_members(source, output, selected):
    """Copy compressed payloads and let ZipFile generate a new ZIP64 directory."""
    entries = sorted(selected, key=lambda member: member.header_offset)
    source_digest = hashlib.sha256()
    with source.open("rb") as stream, ZipFile(output, "x", allowZip64=True) as target:
        for number, member in enumerate(entries, 1):
            seek_payload(stream, member)
            entry = copy(member)
            entry.extra = b""
            entry.flag_bits &= ~(1 << 3)  # Size and CRC are already in the new local header.
            entry.header_offset = target.fp.tell()
            target.fp.write(entry.FileHeader(zip64=max(entry.file_size, entry.compress_size) >= 2**31))
            hash_payload(stream, entry.compress_size, source_digest, target.fp)
            target.filelist.append(entry)
            target.NameToInfo[entry.filename] = entry
            target.start_dir = target.fp.tell()
            if number % 25_000 == 0:
                print(f"{output.name}: copied {number}/{len(entries)}", flush=True)
    target_digest = hashlib.sha256()
    with output.open("rb") as stream, ZipFile(output) as target:
        actual = target.infolist()
        if len(entries) != len(actual):
            raise ValueError("Filtered ZIP count mismatch")
        for member, entry in zip(entries, actual, strict=True):
            fields = ("filename", "CRC", "file_size", "compress_size", "compress_type")
            if any(getattr(member, field) != getattr(entry, field) for field in fields):
                raise ValueError("Filtered member metadata mismatch")
            seek_payload(stream, entry)
            hash_payload(stream, entry.compress_size, target_digest)
    if source_digest.digest() != target_digest.digest():
        raise ValueError("Filtered compressed payload differs from original")
    return {
        "members": len(entries),
        "zip_bytes": output.stat().st_size,
        "uncompressed_bytes": sum(member.file_size for member in entries),
        "compressed_payload_sha256": target_digest.hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("audio", "label", "output"):
        parser.add_argument(f"--{option}", type=Path, required=True)
    args = parser.parse_args()
    output = inside_lab(args.output)
    wav_members, label_members = [], []
    speakers = set()
    counts = Counter()
    with ZipFile(args.audio, metadata_encoding="cp949") as audio, ZipFile(
        args.label, metadata_encoding="cp949"
    ) as labels:
        wav_index = index(audio, ".wav")
        label_index = index(labels, ".json")
        if wav_index.keys() != label_index.keys():
            raise ValueError("WAV and JSON member sets differ")
        for stem, entry in label_index.items():
            data = json.loads(labels.read(entry))
            band = re.sub(r"\s+", "", str(data["화자정보"]["Age"]))
            if not re.fullmatch(r"20[~～∼–-]29", band):
                continue
            if PurePosixPath(data["파일정보"]["FileName"]).stem.casefold() != stem:
                raise ValueError("Label points to a different WAV")
            counts[data["화자정보"]["Gender"]] += 1
            speakers.add(str(data["기본정보"]["NumberOfSpeaker"]))
            wav_members.append(wav_index[stem])
            label_members.append(entry)
    if not wav_members:
        raise ValueError("No 20–29 WAV/JSON pairs")
    members = [*wav_members, *label_members]
    required = sum(member.compress_size + 512 + 2 * len(member.filename.encode("utf-8")) for member in members)
    if shutil.disk_usage(output.parent).free < required:
        raise ValueError(f"Filtered ZIPs need approximately {required} free bytes")
    print(f"Matched {len(wav_members)} WAV/JSON pairs from {len(speakers)} speakers", flush=True)
    output.mkdir(parents=True)
    wav_report = copy_members(args.audio, output / f"{args.audio.stem}-age20.zip", wav_members)
    label_report = copy_members(args.label, output / f"{args.label.stem}-age20.zip", label_members)
    report = {
        "age": "20~29", "speakers": len(speakers), "clips_by_gender": dict(counts),
        "audio_source": args.audio.name, "label_source": args.label.name,
        "audio": wav_report, "labels": label_report,
    }
    write_json(output / "verified.json", report)
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
