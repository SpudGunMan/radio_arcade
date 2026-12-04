"""Progressive short/extended code, local reconstruction and zero RF overhead."""
import pytest
from radio_arcade.live_games import LiveGames,submission,QUESTIONS,GAMES
from radio_arcade.live_round_codes import code_hint,split_code,GAME_CODES
from radio_arcade.live_extended import reconstruct,make_descriptor,BAND_BANK
from radio_arcade.live_dx import checkin_packet
from radio_arcade.wire import encode,decode

@pytest.mark.parametrize('game',['trivia','minority','geography','dx_checkin'])
def test_full_extended_code_rebuilds_host_question_and_uses_identical_rf(game,tmp_path):
    host=LiveGames(tmp_path/(game+'.db'))
    host.start(1,game=game)
    round=host.snapshot()['round']
    ext=round['extended_code']
    assert ext is not None and ext[:4]==round['code'] and ext[4]=='-'
    assert len(ext)==9
    parsed=reconstruct(ext)
    assert parsed['game']==game
    assert parsed['prompt']==round['question'] or game=='dx_checkin'
    if game=='geography':
        assert parsed['geo']['markers']==round['geo']['markers']
    else:
        assert parsed['choices']==round['choices']
    assert code_hint(ext)['code']==round['code']
    assert code_hint(ext.replace('-',''))['code']==round['code']
    if game=='dx_checkin':
        a=encode(checkin_packet('AG7SU',round['code'],'CN85'))
        b=encode(checkin_packet('AG7SU',ext,'CN85'))
    else:
        a=encode(submission('AG7SU',round['code'],'A'))
        b=encode(submission('AG7SU',ext,'A'))
    assert a==b
    host.close()


def test_party_vote_options_reconstruct_at_each_stage(tmp_path):
    class Clock:
        def __init__(self):self.now=1000
        def __call__(self):return self.now
        def advance(self,n):self.now+=n
    clock=Clock();host=LiveGames(tmp_path/'vote.db',clock)
    host.start(1,mode='party',bands=['20m','40m'],game='minority',vote_minutes=1,reveal_seconds=1)
    host.reveal();clock.advance(1);host.tick()
    game_vote=host.snapshot()['round']
    assert reconstruct(game_vote['extended_code'])['choices']==game_vote['choices']
    host.reveal();clock.advance(1);host.tick()
    band_vote=host.snapshot()['round']
    assert reconstruct(band_vote['extended_code'])['choices']==band_vote['choices']
    host.close()


def test_short_only_remains_playable_and_new_extended_codes_validate():
    assert split_code('5abc')==('5ABC',None)
    assert split_code('5abc-4000')==('5ABC',0x4000)
    assert split_code('5abc4000')==('5ABC',0x4000)
    assert reconstruct('5ABC') is None
    assert len(GAME_CODES)==len(set(x[0] for x in GAME_CODES.values()))
    for invalid in ('0000','DABC','FFFFFFFF','5ABC-3FFF','5ABC-8000',
                    '5ABC-FFFF','5ABC-0000','5ABC:4000','5ABC-4000-1111',''):
        with pytest.raises(ValueError):split_code(invalid)
    for invalid in ('1ABC-7FFF','1ABC-43FF','2ABC-4001','5ABC-4004','6ABC-4001',
                    '3ABC-4000','4ABC-4000'):
        with pytest.raises(ValueError):reconstruct(invalid)


def test_unsupported_band_and_trivia_descriptors_fall_back_to_short_code():
    assert make_descriptor('band_vote','4ABC',options=['160m']) is None
    assert make_descriptor('trivia','1ABC',question_index=5000,choices=[]) is None
    assert make_descriptor('geography','5ABC',correct=-1) is None
