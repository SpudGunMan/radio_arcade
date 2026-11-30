# Third-party notices

The MIT License in [`LICENSE`](LICENSE) applies to Radio Arcade's original
source code, documentation, and assets unless a file or component is identified
here as third-party material. This project license does not change the separate
terms of third-party material.

## Ragtime Python plugin SDK

`integrations/ragtime/ragtime_plugin/` is the Python plugin SDK from
[Jeff Baitis's Ragtime](https://github.com/baitisj/ragtime), redistributed
under its MIT License. The original Ragtime license is included at
[`integrations/ragtime/LICENSE-RAGTIME-SDK`](integrations/ragtime/LICENSE-RAGTIME-SDK).
This SDK is bundled so Ragtime can install Radio Arcade directly from
`integrations/ragtime/plugin.json`, following Ragtime's standard Plugins UI.

## ENABLE1 word list

`radio_arcade/games/data/enable1.txt` is the public-domain ENABLE1 list. Its
origin and requested attribution are recorded in
[`radio_arcade/games/data/ENABLE1-LICENSE.txt`](radio_arcade/games/data/ENABLE1-LICENSE.txt).

## PICO-8 exported cartridge

`radio_arcade/web_assets/siege-crawl.html` and
`radio_arcade/web_assets/siege-crawl.js` are generated PICO-8 exports. The
JavaScript includes the PICO-8 player runtime, which is not relicensed under
MIT. Lexaloffle permits exported cartridge files to be used, altered, and
redistributed when the cartridge author grants permission. The MIT License
grants permission for the Signal Siege cartridge authored for this project;
the bundled PICO-8 runtime remains subject to Lexaloffle's terms. See the
[PICO-8 FAQ](https://www.lexaloffle.com/pico-8.php?page=faq), which describes
the export permissions and requires permission from contributing cartridge
authors.
