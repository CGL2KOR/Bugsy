# Bugsy

A little rusty robot (or you, as a 3D avatar) that lives on your Windows desktop.
It walks along the top edges of your windows and the taskbar, climbs the screen
edges, walks upside down along the top of the screen, climbs down the sides of
windows, hangs from window corners, jumps down with a somersault, rides along when
you move a window, has feelings, gets hungry, takes naps, chats, and keeps your
workday healthy with meeting reminders and your own reminders.

Built with Qt (PySide6): real per-pixel transparency, so everything has smooth
edges, soft shadows and glossy shading.

## Install and run

Needs Python 3.9 or newer.

```
install.bat
run.bat
```

`install.bat` installs the required packages (`requirements.txt`) and then tries
each optional extra (`requirements-optional.txt`) on its own: AI depth
(onnxruntime, only for speed), 3D model files (trimesh) and Outlook meetings (pywin32). An extra
that is not yet available for your Python version is skipped and only that
feature stays off. Very new Pythons (3.14, 3.15) often lack onnxruntime for a
while; for every feature, use Python 3.12 (`py -3.12 -m pip ...`).

`run.bat` starts Bugsy without a console window (or run `python main.py` to see
errors). Only one copy runs at a time. To make a standalone `Bugsy.exe` that works
without Python, run `build.bat` and look in `dist\`.

## Shortcuts (work anywhere)

| Keys | What it does |
| --- | --- |
| Ctrl+Alt+B | Hide or show the robot instantly (for when it sits on something you need to read) |
| Ctrl+Alt+N | Quick add: type "call Raj at 4 pm" for a reminder, or anything else for a note |

If another app already uses one of these, Bugsy skips it (see the log). Hovering
over the tray icon shows your next meeting, pipelines and focus time.

## Where it goes

| Where | What it does |
| --- | --- |
| Window tops and the taskbar | Walks, naps, eats, meets friends |
| End of a window top | Hangs from the corner (and pulls itself back up or drops), climbs down the side, walks off, or turns round |
| Screen edges | Climbs up from the taskbar; at the top it walks upside down along the edge of the screen |
| Top of the screen | Sometimes lets go and jumps down with a somersault (and lands a bit dizzy) |
| Side of a window | Climbs down; at the bottom it lets go |

## Feelings

Short emotions on top of the slower needs (hunger, energy, happiness). Each has a
sign above the head, body language and things to say:

Signs only appear while your mouse pointer is near the robot, for a couple of
seconds and partly see-through, so they never sit over text you are reading; the
rest of the time the feeling shows through body language alone. Turn signs off
completely in Settings, General ("Show feeling signs above the head").

| Feeling | When | Shows |
| --- | --- | --- |
| Happy | petted, fed | music notes, bouncing |
| In love | petted 3 times quickly, meeting a friend | floating hearts |
| Excited | snacks, climbing, jumping down from the top | "!" and sparkles, hopping |
| Proud | a reminder answered, pulling itself back up | golden sparkles, puffed up |
| Surprised | grabbed, a fast cursor nearby, a reminder | "!", a little jolt |
| Curious | chasing your cursor | "?", head tilt |
| Scared | hanging from a corner | sweat drops, trembling |
| Dizzy | thrown hard, after a somersault | stars circling, wobbling |
| Grumpy | (angry) | red anger mark, shaking |
| Sad, hungry | low happiness, high hunger | rain cloud, apple thought bubble, drooping, slower walk |
| Bored | nobody played for 10 minutes | "...", drooping |
| Sleepy | low energy, late at night | zz, naps more |

## Playing with them

| Do this | What happens |
| --- | --- |
| Click a bug | Pet it: hearts, and it gets happier |
| Drag and release | Pick it up and throw it |
| Double-click | Jump |
| Right-click (or the tray icon) | Mood and needs, focus mode, do not disturb, quick add, notes, today's meetings, feed, settings, exit |
| Right-click, Feed | Drops a snack from your cursor; a hungry bug on the same ledge walks over and eats it |

They get hungry over about an hour, nap when tired, look sad when ignored, meet
each other on ledges and share hearts, greet you in the morning and comment on
the window they land on. They hide while a full-screen game, slideshow or video
is in front.

## Your avatar, in 3D

Settings, Avatar:

| Style | What you get |
| --- | --- |
| Robot (default) | The steampunk robot, pre-rendered from every angle (in `models/default_avatar`), so it starts instantly and turns all the way round |
| Classic bug | The ladybug, bumblebee, emerald and midnight beetles |
| My picture | Your picture, background removed, hopping around. It mirrors to face where it walks |
| My picture in 3D | Bugsy builds a 3D turn-table from your picture: it turns about 35 degrees as it walks and looks towards your cursor, with lighting that moves as it turns |
| 3D model file | A real model (.glb, .gltf, .obj, .ply) that turns all the way round. Make one from a photo with Tripo, Meshy or TRELLIS. "Model facing" fixes a model that faces the wrong way |

For the best 3D from a picture, Bugsy uses AI depth: Depth Anything V2 (small,
Apache-2.0). The model ships in the `models` folder, already converted for
Bugsy's own numpy engine, so it works on any Python version, offline, with no
extra install. If onnxruntime happens to be installed, Bugsy uses it instead and
the first build is about twice as fast. Untick "Use AI depth" to get the softer
"balloon" shape instead.

Building the 3D frames takes a few seconds the first time; they are cached, so
later starts are instant. Your picture never leaves your computer.

## Productivity

| Feature | How it works |
| --- | --- |
| My reminders | Any time and message; daily, on weekdays, or once |
| Meetings | Read from the classic Outlook desktop app (needs pywin32), or added by hand. A card pops up 5 min before with a **Join now** button for Teams, Zoom or Meet links |
| Focus mode | 25 min with no small talk or routine reminders, then a break card |
| Do not disturb | Mutes everything except meetings |
| Today | Settings, Today: reminders done, focus sessions, meetings joined |
| Wrap-up | At the end of your work hours a card sums up the day (also in the right-click menu) |

All times are shown and typed in 12-hour format (for example 4:30 PM).

**Voice:** reminders and meeting reminders are also read aloud ("Hey Alex,
meeting reminder. Sprint review at 3:00 PM. It starts in 5 minutes."). Small
talk stays silent. Settings, General, Voice: pick one **language** (English
(India) by default) and a **voice** for it, shown by its plain name (Heera ·
Female, Ravi · Male), then set speed and volume and press Test voice.

It uses the voices built into Windows, offline, with no extra package: the
modern voices (the ones you add in Windows Settings, Time and language, Speech,
including English (India)), with the classic Desktop voices (David, Zira) as a
fallback. If a language has no voice yet, the Settings window shows how to add
one and has a button that opens the right Windows page.

Reminder cards have real buttons (Done, Snooze 10 min, Join now) and stay up to
90 seconds; hovering keeps them open. Focus mode lets your own reminders and
meetings through. Reminders only fire on your work days, inside your work hours.

Outlook: only the classic desktop Outlook can be read. With new Outlook, add
meetings by hand in Settings, Meetings. Bugsy re-reads the calendar every 5 min.

## CI pipelines

Settings, Pipelines. Bugsy watches your pipelines and reacts: a **red card and a
sad robot** when a build fails (naming the failed job, with an **Open job**
button), a **green card and a proud robot** when it is fixed. It reads only; it
never starts or changes builds.

| Provider | Status |
| --- | --- |
| GitLab (gitlab.com or your company server) | Active |
| GitHub, Bitbucket | Coming soon |
| Azure DevOps, Jenkins, IBM RTC / EWM | Coming soon |

Setup for GitLab:

1. In GitLab: your avatar, Preferences, Access tokens. A fine-grained token with
   **CI/CD > Pipeline: Read** is enough (or a classic token with **read_api**).
2. In Bugsy: enter the server (for example `https://gitlab.com` or your company
   GitLab), the token and your GitLab username, and press **Test connection**.
3. Add at least one project: paste its link from the browser, type
   `group/project`, or press **Find my projects** (needs a token that can list
   projects). Branches are optional; empty means all branches. Each project
   shows a check mark once Bugsy can read its pipelines.
4. Save. The line at the top of the tab says what Bugsy is doing, for example
   "Watching 2 project(s), checked 4:41 PM", or what is still missing.
5. Tell me when: a build fails or is fixed (always), a build passes, a pipeline
   starts or is scheduled (a short blue card), only for pipelines I started.
   Bugsy checks every 90 seconds, and every 20 seconds while something is
   running. Right-click, Pipelines, Check now fetches straight away.

The token is encrypted for your Windows account (DPAPI), never stored as plain
text. Requests follow the PC's proxy settings and trust the Windows certificate
store; if your company network still rejects the certificate, `pip install
truststore` and restart. Right-click, Pipelines lists the watched branches with
their status; the tray tooltip shows how many are failing or running.

## Files

Settings, stats and pet needs: `%APPDATA%\Bugsy\settings.json`. Log:
`%APPDATA%\Bugsy\bugsy.log`. 3D frame cache: `%APPDATA%\Bugsy\cache\`.

```
main.py                 entry point, logging, single-instance check
bugsy/app.py            main loop, menus, reminders, focus, feeding, meetings
bugsy/pet.py            one pet: window, behaviour, mouse, 3D facing
bugsy/renderer.py       all drawing (QPainter): bugs, avatars, hearts, snacks
bugsy/avatar.py         picture avatars: background removal, soft edges
bugsy/avatar3d.py       3D turn-tables from a picture or a model file
bugsy/depth.py          AI depth (Depth Anything V2): onnxruntime or the numpy engine
bugsy/tinyonnx.py       small numpy ONNX runner, so no onnxruntime is needed
models/                 the converted depth model (see models/NOTICE.txt) and default_avatar/ (the robot)
tools/                  convert_depth_model.py: .onnx to Bugsy's .npz
bugsy/bubble.py         speech bubbles and reminder cards
bugsy/settings_window.py, style.py, tray.py, food.py
bugsy/reminders.py      reminder scheduling (no UI, unit tested)
bugsy/outlook.py        today's meetings from Outlook, in a background thread
bugsy/physics.py, world.py, winapi.py   gravity, ledges, Windows calls
bugsy/emotions.py       feelings: triggers, signs, body language
bugsy/pipelines.py      CI pipeline watcher (GitLab provider, change tracking)
bugsy/secret.py         token encryption (Windows DPAPI)
bugsy/voice.py          spoken reminders: modern + classic Windows voices, via a hidden PowerShell
bugsy/needs.py, phrases.py, skins.py, config.py, autostart.py
tests/                  python -m unittest discover tests
```


## Bugsy's character

| | |
|---|---|
| Personality | Settings, General, Appearance: Cheerful, Grumpy engineer, Calm or Hyper. Changes what Bugsy says, how fast it moves and how jumpy it is |
| Build drama | Paces nervously while a pipeline runs, facepalms when it fails, jumps and cheers when it passes |
| Daily routine | Morning coffee mug, a short nap after lunch, waves goodbye at work end, nags you to go home after 9 PM |
| Coding mode | Stays quiet while you type steadily; after a long session suggests a stretch |
| Meeting manners | Puts on headphones and sits quietly in the bottom-right corner during a meeting, waves when you are back |
| Curiosity | Peeks at new windows you open |
| Favourite spot | Remembers the app you drop it on most and likes to stay there |
| Collection | Finds one small thing most work days; see Settings, Today, Bugsy's shelf |
| Friendship | Grows with petting, feeding and daily visits: New friend, Buddy, Good friend, Best friend |
| Sulking | Away for 3+ days and Bugsy turns its back until you pet it |
| Special days | Party hat on New Year and Bugsy's birthday, Santa hat at Christmas, a lamp at Diwali |
