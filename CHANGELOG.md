# Changelog

## 1.2.5\\n- Endurance Watch: wave progress, wargame warnings, knocked-down pings and a run summary.\\n\\n## 1.2.5

- Live watching: the screen is read about once a second, so results and reward screens are picked up right away.
- Mission clips: a short video is posted after a victory or defeat, then deleted from your PC.
- The dashboard is now the newest message, at the bottom of the channel.
- Only the newest screenshot or clip pings.
- Tracks Fortnite while you are tabbed out (not while minimised).
- New dependency: run `pip install -r requirements.txt` again.

## 1.1.0

- The app has its own icon.
- The hero role (Constructor, Outlander, Soldier, Ninja) is recognised from the icon in front of the hero name.
- Fixed an extra "R" in front of hero names (the role icon was being read as a letter).

## 0.2.1

- Fixed `Failed loading language 'eng'`: a missing English language file is now downloaded automatically.

## 0.2.0

- New desktop window (dark and light theme): dashboard, settings page, advanced screen areas, weapons, log.
- Every mission is a session with an id (#1, #2, ...). It is counted once, when its victory or defeat screen appears.
- A new mission can only start after the lobby has been seen, which stops false starts during the reward screens.
- Reads the in-game menu (Tab): the Objectives tab names the mission, zone and level; the Loadout tab reads the hero, abilities and gadgets.
- Mission name is read from the top of the objectives bar, so it works with any party size.
- Check frames are kept in memory only; the only periodic screenshot posted to Discord is the 5-minute one.
- Global keyboard shortcuts and quiet desktop notifications (Windows).
- Leftover "mission in progress" data from an earlier run is no longer counted (it used to show 1000+ minutes).

## 0.1.0

- First version: screen reader, Discord dashboard that stays the first message, mission and quest messages.
