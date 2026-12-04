"""Deterministic, bundled NCVEC amateur-radio exam questions for Arcade Live.

Version ncvec-2026-v1 is frozen for eight-character game-code decoding. The
question order and eight answer permutations are part of the wire *metadata*
protocol and must not be modified in-place; release a new version instead.
Original question pools are public domain, attribution included in JSON.
"""
from __future__ import annotations
import json
from functools import lru_cache
from itertools import permutations
from pathlib import Path

BANK_FILE = Path(__file__).with_name('data') / 'ncvec-2026-v1.json'
# Balanced across the four positions for the correct response (two each).
_PERMS = tuple(permutations(range(4)))
TRIVIA_PERMUTATIONS = tuple(_PERMS[i] for i in (0,6,8,9,5,19,22,23))
TRIVIA_ID_BITS = 11
TRIVIA_PERM_BITS = 3
TRIVIA_BANK_CAPACITY = 1 << TRIVIA_ID_BITS


@lru_cache(maxsize=1)
def bank_rows():
    data=json.loads(BANK_FILE.read_text(encoding='utf-8'))
    if data.get('format')!='arcade-ncvec-2026-v1':
        raise ValueError('Unsupported NCVEC trivia bank version')
    raw=data['questions']
    if len(raw)>TRIVIA_BANK_CAPACITY or not raw or data.get('question_count')!=len(raw):
        raise ValueError('NCVEC trivia bank does not fit extended codes')
    rows=[]
    for item in raw:
        if len(item)!=7 or len(item[0])!=5 or len(item[2:6])!=4:
            raise ValueError('Invalid NCVEC question row')
        qid,question,*answers_and_correct=item
        answers=answers_and_correct[:4]
        correct=answers_and_correct[4]
        if type(correct) is not int or not 0<=correct<4:
            raise ValueError('Invalid NCVEC answer index')
        # Existing LiveGames.QUESTIONS API assumes the first answer is correct.
        ordered=[answers[correct]]+[a for i,a in enumerate(answers) if i!=correct]
        rows.append((qid,question,tuple(ordered)))
    return tuple(rows)


def trivia_questions():
    return tuple((q,*choices) for _id,q,choices in bank_rows())


def trivia_identifier(index):
    return bank_rows()[index][0]
