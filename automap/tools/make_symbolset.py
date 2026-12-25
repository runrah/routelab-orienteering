"""Derive a clean ISOM 2017-2 symbol set (.ocd without objects) from an
existing OCD 11/12 map.  Usage: make_symbolset.py source.ocd out.ocd"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from automap import ocd

NOT_ISOM = {410003, 410004, 526006}      # private symbols found in the source map

src = ocd.read(sys.argv[1])
out = ocd.clean_symbol_set(src, keep=lambda s: 101000 <= s.number <= 715999 and s.number not in NOT_ISOM)
out.strings.append((1039, 0, ocd.scale_string(10000, 0, 0)))
out.strings.append((1030, 0, ocd.view_string()))
ocd.write(out, sys.argv[2])
print(f"{len(out.symbols)} symbols, {len(out.strings_of(9))} colours -> {sys.argv[2]}")
