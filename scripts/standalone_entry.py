"""Entry point for packaged desktop builds; no interpreter prerequisite."""
import sys

def smoke():
    import os
    import tempfile
    from contextlib import nullcontext
    from pathlib import Path
    os.environ['QT_QPA_PLATFORM']='offscreen'
    profile = os.environ.get('RADIO_ARCADE_PACKAGE_SMOKE_HOME')
    with (nullcontext(profile) if profile else tempfile.TemporaryDirectory(prefix='arcade-smoke-')) as home:
        os.environ['RADIO_ARCADE_HOME']=home
        from PySide6.QtWidgets import QApplication
        from radio_arcade import __version__
        from radio_arcade.desktop import OnboardingDialog,SettingsDialog
        from radio_arcade.settings import Settings
        from radio_arcade.transport_factory import create_service
        from radio_arcade.live_desktop import show_live_games
        from PySide6.QtWidgets import QWidget
        app=QApplication([])
        welcome=OnboardingDialog()
        assert welcome.windowTitle()=='Welcome to Radio Arcade'
        s=Settings(callsign='PLAYER',transport='practice',locator='CN85pm')
        dialog=SettingsDialog(s)
        assert dialog.locator.text()=='CN85pm'
        engine=create_service(s)
        try:
            assert engine.registry.by_key('tic-tac-toe')
            parent=QWidget();parent.engine=engine
            show_live_games(parent)
            assert parent._live_dialog.isVisible()
            parent._live_dialog.close();parent.close()
        finally:engine.close()
        from radio_arcade.live_dx_profile import remembered_grid
        assert remembered_grid(engine)=='CN85'
        import radio_arcade
        root=Path(radio_arcade.__file__).parent
        for file in ('data/geo_challenge.json','data/ncvec-2026-v1.json','data/gear_mode_map.json','games/data/enable1.txt','games/data/world_conquest_regions.geojson'):
            assert (root/file).is_file(),file
        print('Radio Arcade '+__version__+' packaged smoke passed',flush=True)

if __name__=='__main__':
    if '--package-smoke-test' in sys.argv:
        import os
        log = os.environ.get('RADIO_ARCADE_PACKAGE_SMOKE_LOG')
        if log:
            import contextlib
            import traceback
            with open(log, 'w', encoding='utf-8', buffering=1) as output:
                with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
                    try:
                        smoke()
                    except Exception:
                        traceback.print_exc()
                        sys.exit(1)
        else:
            smoke()
    else:
        from radio_arcade.desktop import main
        main()
