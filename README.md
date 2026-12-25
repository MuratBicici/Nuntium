# Nuntium

The notifications of Windows in a panel along the right edge of the screen (the left one when its bell is on that side of Corium's bar). Part of the ium family; runs on its own or inside Corium.

- The notifications in Windows' notification centre, newest first, grouped by app. A closed group shows its newest card with the rest stacked behind it.
- A click hands the notification to its app, as Windows does, and takes it away. Slide a card aside or middle-click it to remove it;
  the cross on an app's header removes all of its notifications, Clear removes them all (Delete key too).
- Do Not Disturb switches Windows' own setting.
- Pictures are shown only from this computer: from the app's own folder or from the copy Windows saved for its banner. Nothing is downloaded.

Windows keeps showing its own banners; Nuntium only lists what is in the notification centre.
The first time, Windows may ask whether programs may read the notifications (Settings > Privacy & security > Notifications).

Open it from its tray icon, with Ctrl+Alt+N, or with `nuntium --show`.

## Installing it

Windows 10 (1809) or later, 64-bit. With [Corium](https://github.com/MuratBicici/Corium), add Nuntium from Corium's list; that is the smallest download.
On its own: download `Nuntium-<version>-setup.exe` from the latest release and open it; no administrator rights are needed.
The files are not signed, so Windows may say that it does not know the publisher. The portable zip runs from any folder and keeps its data there.

## Settings and updates

The number beside the bell, and where the cards appear. Alone, the settings also hold the shortcut, the language, the look of the ium family (dark or light, the wallpaper's colours or your
own) and the updates; inside Corium those last two are in Corium's settings.

An installed Nuntium looks once a day on GitHub for a new version and changes over while its window is closed. The settings can turn that into a question, or off.
It is a plain download: nothing about you or your computer is sent. Run from source, it looks for nothing.

## Development

    py -3.12 -m venv .venv
    .venv\Scripts\pip install -e ..\iumkit -e .[dev]
    .venv\Scripts\python -m nuntium --show
    .venv\Scripts\python -m pytest -q
    .venv\Scripts\pyinstaller --noconfirm packaging\nuntium.spec

The tests use a made-up notification centre: they neither read nor remove your notifications.

MIT licence. See THIRD_PARTY.md for the software in the released files and the methods adapted from YASB.
