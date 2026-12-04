"""Official NCVEC pools are pinned and reconstructible with zero extra RF."""
import collections
import hashlib
import json
import random
from pathlib import Path
import pytest
from radio_arcade.live_trivia_bank import (BANK_FILE, bank_rows, trivia_identifier,
    TRIVIA_PERMUTATIONS,TRIVIA_BANK_CAPACITY)
from radio_arcade.live_games import QUESTIONS,trivia_round,LiveGames,submission
from radio_arcade.live_extended import reconstruct,make_descriptor
from radio_arcade.wire import encode


def test_bank_has_official_current_pools_without_figure_dependence():
    data=json.loads(BANK_FILE.read_text())
    assert data['format']=='arcade-ncvec-2026-v1'
    assert data['question_count']==1386
    assert len(QUESTIONS)==len(bank_rows())==1386
    assert collections.Counter(trivia_identifier(i)[0] for i in range(len(QUESTIONS)))=={
        'T':397,'G':418,'E':571}
    assert all(len(q)==5 for q in QUESTIONS)
    assert all(len(set(q[1:]))==4 for q in QUESTIONS)
    assert all(not any(phrase in row[1].lower() for phrase in ('figure t-', 'figure g7-', 'figure e')) for row in bank_rows())
    assert not any('10-ohm resistor connected to 12 volts' in q[0] for q in QUESTIONS)
    assert set(data['source_files'])=={'technician','general','extra'}
    assert all(len(m['sha256'])==64 for m in data['source_files'].values())


def test_extended_trivia_codes_reconstruct_every_question_and_order():
    assert len(QUESTIONS)<=TRIVIA_BANK_CAPACITY
    assert len(TRIVIA_PERMUTATIONS)==8
    assert len(set(TRIVIA_PERMUTATIONS))==8
    assert collections.Counter(order.index(0) for order in TRIVIA_PERMUTATIONS)=={
        0:2,1:2,2:2,3:2}
    for index,question in enumerate(QUESTIONS):
        for order in TRIVIA_PERMUTATIONS:
            choices=[question[i+1] for i in order]
            desc=make_descriptor('trivia','1ABC',question_index=index,choices=choices)
            assert desc is not None
            actual=reconstruct(f'1ABC-{desc:04X}')
            assert actual['prompt']==question[0]
            assert actual['choices']==choices
            assert actual['question_pool_id']==trivia_identifier(index)
            assert actual['question_id']==index
            assert choices[order.index(0)]==question[1]


def test_trivia_generator_uses_frozen_permutations_without_repetition():
    seen=set()
    for i in range(65):
        index,prompt,choices,correct=trivia_round(seen)
        assert index not in seen
        seen.add(index)
        assert prompt==QUESTIONS[index][0]
        assert choices[correct]==QUESTIONS[index][1]
        assert make_descriptor('trivia','1ABC',question_index=index,choices=choices)
    assert len(seen)==65


def test_recent_ncvec_question_has_same_on_air_message_with_either_code(tmp_path):
    host=LiveGames(tmp_path/'host.sqlite3')
    host.start(1,game='trivia')
    round_=host.snapshot()['round']
    assert round_['extended_code']
    assert len(encode(submission('AG7SU',round_['code'],'A')))==len(
        encode(submission('AG7SU',round_['extended_code'],'A')))
    assert encode(submission('AG7SU',round_['code'],'A'))==encode(
        submission('AG7SU',round_['extended_code'],'A'))
    assert reconstruct(round_['extended_code'])['prompt']==round_['question']
    host.close()


def test_bank_manifest_and_order_are_frozen_for_cross_client_consistency():
    # Changing the bank would silently map an already-announced 8-hex code
    # to a different question. Future pool updates need a version strategy.
    contents=BANK_FILE.read_bytes()
    assert hashlib.sha256(contents).hexdigest()== 'dd5e5dc4978d3047ee7eae9751cb6d97d87eed655ed69be60f8fc06b990971ab'
