#!/usr/bin/env python3
"""Regenerate Arcade Live's fixed, deterministic NCVEC question bank.

Usage: python3 scripts/build_ncvec_trivia_bank.py <machine-readable-pools-clone>
The input is https://github.com/russolsen/ham_radio_question_pool at a pinned
revision (see the data manifest). The original questions are NCVEC public
domain. We exclude figure-dependent questions because the UI cannot yet render
them on all clients. Generated bank order must be frozen per protocol version.
"""
from __future__ import annotations
import hashlib
import json
import re
import sys
from pathlib import Path

SOURCES=(('technician','technician-2026-2030'),
         ('general','general-2023-2027'),
         ('extra','extra-2024-2028'))
EXCLUDED={'G1A04','G1C09','E4D05','E6D07','E2A13'}
OUTPUT=Path(__file__).resolve().parents[1]/'radio_arcade/data/ncvec-2026-v1.json'


def build(root):
    results=[];manifest={}
    for cls,folder in SOURCES:
        path=root/folder/(folder+'.json')
        raw=path.read_bytes()
        manifest[cls]={'source':folder,'sha256':hashlib.sha256(raw).hexdigest()}
        entries=json.loads(raw)
        for entry in sorted(entries,key=lambda q:q['id']):
            id_=entry['id'];text=entry['question'].strip()
            choices=tuple(a.strip() for a in entry['answers'])
            if id_ in EXCLUDED or entry.get('figure') or re.search(r'\b(figures?|diagrams?|schematics?)\s+[A-Z]?[\d-]',text,re.I):continue
            if not re.fullmatch(r'[TGE]\d[A-Z]\d\d',id_):raise ValueError('Bad question ID '+id_)
            if len(choices)!=4 or not 0<=entry['correct']<4 or any(not c for c in choices):
                raise ValueError('Bad question choices '+id_)
            if not text or len(set(choices))<4:
                raise ValueError('Ambiguous question choices '+id_)
            results.append([id_,text,*choices,entry['correct']])
    if len(results)>2048:raise ValueError('Current descriptor has only 2048 NCVEC question IDs')
    ids=[row[0] for row in results]
    if len(set(ids))!=len(ids):raise ValueError('Duplicate NCVEC question ID')
    return {'format':'arcade-ncvec-2026-v1','question_count':len(results),
            'source_commit':'6122699c9541f26d88298db379b5e252885c42a2',
            'source_repository':'https://github.com/russolsen/ham_radio_question_pool',
            'license':'NCVEC Question Pool Committee public domain',
            'source_files':manifest,
            'questions':results}


def main():
    if len(sys.argv)!=2:raise SystemExit('Provide cloned machine-readable pool directory')
    data=build(Path(sys.argv[1]))
    OUTPUT.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':'))+'\n')
    counts={cls:sum(row[0].startswith(cls[0].upper()) for row in data['questions'])
            for cls,_ in SOURCES}
    print('Saved',OUTPUT,'count:',data['question_count'],'by class:',counts)

if __name__=='__main__':main()
