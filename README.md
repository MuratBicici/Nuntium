# Nuntium

The notifications of Windows in a panel along the right edge of the screen. Part of the ium family; runs on its own or inside Corium.

- The notifications in Windows' notification centre, newest first, grouped by app. A closed group shows its newest card with the rest stacked behind it.
- A click hands the notification to its app, as Windows does, and takes it away. Slide a card aside or middle-click it to remove it;
  the cross on an app's header removes all of its notifications, Clear removes them all (Delete key too).
- Do Not Disturb switches Windows' own setting.
- Pictures are shown only from this computer: from the app's own folder or from the copy Windows saved for its banner. Nothing is downloaded.

Windows keeps showing its own banners; Nuntium only lists what is in the notification centre.
The first time, Windows may ask whether programs may read the notifications (Settings > Privacy & security > Notifications).

Open it from its tray icon, with Ctrl+Alt+N, or with `nuntium --show`.

## Development

    py -3.12 -m venv .venv
    .venv\Scripts\pip install -e ..\iumkit -e .[dev]
    .venv\Scripts\python -m nuntium --show
    .venv\Scripts\python -m pytest -q
    .venv\Scripts\pyinstaller --noconfirm packaging\nuntium.spec

The tests use a made-up notification centre: they neither read nor remove your notifications.

MIT licence. See THIRD_PARTY.md for the software in the released files and the methods adapted from YASB.
