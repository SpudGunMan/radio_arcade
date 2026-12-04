"""One-click full window is optional, local-only, and does not take modem control."""
from __future__ import annotations
import json
import os
from pathlib import Path
from unittest.mock import Mock
from zipfile import ZipFile

import pytest
from radio_arcade.companion_url import local_game_url
from radio_arcade.companion_launcher import bundled_companion,companion_filename,launch_companion,installed_plugin_root
from scripts.build_ragtime_plugin import output_archive


@pytest.mark.parametrize('unsafe',[
    'https://127.0.0.1:8080/',
    'http://example.net:8080/',
    'file:///etc/passwd',
    'http://127.0.0.1/',
    'http://127.0.0.1:bad/',
    'http://user:secret@127.0.0.1:8080/',
    'http://127.0.0.1:8080/#fragment',
    'http://127.0.0.1:8080/\\evil',
    'javascript:alert(1)',
    'http://127.0.0.1:8080/\nevil',
])
def test_companion_only_accepts_loopback_game_server(unsafe):
    with pytest.raises(ValueError):local_game_url(unsafe)


def test_companion_accepts_game_deeplink():
    assert local_game_url('http://127.0.0.1:8765/?session=abc') == 'http://127.0.0.1:8765/?session=abc'


def test_no_bundle_means_no_spawn(tmp_path):
    fn=Mock()
    assert bundled_companion(tmp_path,'linux') is None
    assert launch_companion(tmp_path,'http://127.0.0.1:8765/',platform='linux',popen=fn) is False
    fn.assert_not_called()


@pytest.mark.skipif(os.name=='nt',reason='POSIX executable mode')
def test_unix_binary_exec_and_windows_executable(tmp_path):
    fn=Mock()
    f=tmp_path/companion_filename('linux')
    f.parent.mkdir(parents=True);f.write_bytes(b'private executable stub')
    url='http://127.0.0.1:8765/?session=x'
    assert launch_companion(tmp_path,url,platform='linux',popen=fn) is True
    args,kwargs=fn.call_args
    assert args[0]==[str(f),'--url',url]
    assert kwargs['close_fds'] and kwargs['start_new_session']
    assert os.access(f,os.X_OK)
    fn.reset_mock()
    with pytest.raises(ValueError):launch_companion(tmp_path,'https://evil.com',platform='linux',popen=fn)
    fn.assert_not_called()


@pytest.mark.skipif(os.name=='nt',reason='Windows symlink privileges vary')
def test_refuse_symlinked_bundle(tmp_path):
    src=tmp_path/'external';src.write_text('danger')
    sub=tmp_path/'companion';sub.mkdir()
    (sub/'RadioArcadeViewer').symlink_to(src)
    assert bundled_companion(tmp_path,'linux') is None


@pytest.mark.parametrize('platform', ['unix','windows','macos'])
def test_release_zip_includes_self_contained_companion_with_executable_mode(tmp_path,platform):
    binary=tmp_path/'RadioArcadeViewer'
    binary.write_bytes(b'example' * 160_000)
    output=output_archive(tmp_path/'bundle.zip',platform,companion_binary=binary)
    with ZipFile(output) as z:
        manifest=json.loads(z.read('radio-arcade/plugin.json'))
        candidate='radio-arcade/'+companion_filename('darwin' if platform=='macos' else 'win32' if platform=='windows' else 'linux')
        info=z.getinfo(candidate)
        assert (info.external_attr >> 16) & 0o111
        assert z.read(candidate)==binary.read_bytes()
        assert manifest['companion']['owns_radio'] is False
        assert manifest['companion']['requires_python'] is False
        assert manifest['companion']['path']==candidate.removeprefix('radio-arcade/')
        if platform=='macos':assert 'radio-arcade/companion/RadioArcadeViewer.app/Contents/Info.plist' in z.namelist()


def test_no_companion_in_regular_small_plugin_zip(tmp_path):
    output=output_archive(tmp_path/'no-companion.zip','unix')
    with ZipFile(output) as z:
        assert not any(n.startswith('radio-arcade/companion/') for n in z.namelist())
        assert 'companion' not in json.loads(z.read('radio-arcade/plugin.json'))

@pytest.mark.parametrize('platform', ['unix','windows','macos'])
def test_unified_package_can_run_without_system_python(tmp_path,platform):
    runtime=tmp_path/'RadioArcadePlugin'
    runtime.write_bytes(b'runtime' * 180_000)
    viewer=tmp_path/'RadioArcadeViewer'
    viewer.write_bytes(b'viewer' * 180_000)
    output=output_archive(tmp_path/'unified.zip',platform,
                          runtime_binary=runtime,companion_binary=viewer)
    with ZipFile(output) as z:
        manifest=json.loads(z.read('radio-arcade/plugin.json'))
        assert manifest['python_runtime']=='bundled'
        assert manifest['companion']['type']=='local-web-viewer'
        name='RadioArcadePlugin.exe' if platform=='windows' else 'RadioArcadePlugin'
        entry='radio-arcade/runtime/'+name
        assert (z.getinfo(entry).external_attr >> 16) & 0o111
        assert z.read(entry)==runtime.read_bytes()
        assert 'RadioArcadePlugin' in ' '.join(manifest['run'])
        assert 'python' not in ' '.join(manifest['run']).lower()
        assert z.testzip() is None


def test_companion_location_survives_pyinstaller_extraction(monkeypatch,tmp_path):
    import sys
    root=tmp_path/'radio-arcade'
    binary=root/'runtime'/'RadioArcadePlugin'
    binary.parent.mkdir(parents=True)
    binary.write_bytes(b'placeholder')
    monkeypatch.setattr(sys,'executable',str(binary))
    monkeypatch.setattr(sys,'frozen',True,raising=False)
    assert installed_plugin_root('/tmp/_MEIxyz/radio_arcade/ragtime_integration.py')==root


def test_linux_unified_zip_executable_runs_after_zip_installer_drops_mode(tmp_path):
    """Ragtime's wxZipInputStream writes all ZIP entries as ordinary files."""
    import subprocess,sys
    if sys.platform=='win32':pytest.skip('POSIX executable mode semantics')
    exe=Path('dist/plugin-runtime/RadioArcadePlugin')
    if not exe.is_file():pytest.skip('Built standalone plugin runtime not present')
    viewer=Path('dist/companion/RadioArcadeViewer')
    if not viewer.is_file():pytest.skip('Built companion runtime not present')
    output=output_archive(tmp_path/'unified.zip','unix',runtime_binary=exe,companion_binary=viewer)
    with ZipFile(output) as z:
        z.extractall(tmp_path/'install')
    root=tmp_path/'install'/'radio-arcade'
    runtime=root/'runtime'/'RadioArcadePlugin'
    runtime.chmod(0o644)  # exact wxWidgets installer behavior
    manifest=json.loads((root/'plugin.json').read_text())
    try:
        result=subprocess.run(manifest['run'],cwd=root,input='',text=True,
                              capture_output=True,timeout=20)
    except subprocess.TimeoutExpired:
        pytest.fail('Frozen plugin did not terminate after EOF')
    assert result.returncode==0,result.stderr
    assert '"method":"hello"' in result.stdout
    assert bool(runtime.stat().st_mode & 0o100)


def test_ragtime_full_app_prefers_bundled_viewer_without_transmitting(monkeypatch,tmp_path):
    from unittest.mock import patch
    from ragtime_plugin import FakeRagtime,Plugin
    from radio_arcade.ragtime_integration import RagtimeArcade
    plugin=Plugin(app=1,name='Arcade',version='0.3.3',max_data=240)
    host=FakeRagtime(call='AG7SU',app=1)
    bridge=RagtimeArcade(plugin,data_dir=tmp_path,enable_web=True)
    host.attach(plugin);host.pump()
    assert bridge.server is not None
    with patch('radio_arcade.companion_launcher.launch_companion',return_value=True) as launcher, \
         patch('webbrowser.open') as web:
        bridge.raise_full_window()
        launcher.assert_called_once()
        assert launcher.call_args.args[1].startswith('http://127.0.0.1:')
        web.assert_not_called()
    assert not host.sent
    plugin.stop();host.pump()


def test_ragtime_full_app_uses_browser_when_companion_unavailable(monkeypatch,tmp_path):
    from unittest.mock import patch
    from ragtime_plugin import FakeRagtime,Plugin
    from radio_arcade.ragtime_integration import RagtimeArcade
    plugin=Plugin(app=1,name='Arcade',version='0.3.3',max_data=240)
    host=FakeRagtime(call='AG7SU',app=1)
    bridge=RagtimeArcade(plugin,data_dir=tmp_path,enable_web=True)
    host.attach(plugin);host.pump()
    with patch('radio_arcade.companion_launcher.launch_companion',return_value=False), \
         patch('webbrowser.open',return_value=True) as web:
        bridge.raise_full_window()
        assert web.call_count==1
        assert web.call_args.args[0].startswith('http://127.0.0.1:')
    assert not host.sent
    plugin.stop();host.pump()


def test_small_swift_macos_executable_can_be_packaged(tmp_path):
    binary=tmp_path/'RadioArcadeViewer'
    binary.write_bytes(b'SWIFT' * 8000)
    output=output_archive(tmp_path/'macos.zip','macos',companion_binary=binary)
    with ZipFile(output) as z:
        assert z.read('radio-arcade/companion/RadioArcadeViewer.app/Contents/MacOS/RadioArcadeViewer')==binary.read_bytes()
