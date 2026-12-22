"""Things the pets say. {name} is the pet, {owner} the user, {title} a window title."""
import datetime as dt
import random

LINES = {
    "idle": ["Nice desktop.", "*hums*", "What are we working on?", "I like it up here.",
             "Tiny legs, big dreams.", "Is it snack time yet?", "*looks around*",
             "You're doing great.", "Hmm... bugs in your code? Not me!"],
    "happy": ["Best day ever!", "Wheee!", "I love this place!", "*happy wiggle*"],
    "hungry": ["I'm hungry...", "Snack, please?", "Right-click me, Feed!", "My tummy is rumbling."],
    "sleepy": ["*yawn*", "So sleepy...", "Nap time soon."],
    "sad": ["Pet me?", "A little lonely...", "*sigh*"],
    "petted": ["Hehe!", "That tickles!", "Again!", "*purrs like a beetle*"],
    "fed": ["Yum!", "Delicious!", "Crunchy!", "Thank you!"],
    "thrown": ["Wheee!", "Whoa!", "Not again!", "I can fly!"],
    "landed_window": ["Ooh, {title}!", "Hanging out on {title}.", "Comfy spot: {title}"],
    "meet": ["Hi, friend!", "Oh hey!", "Bug hug!"],
    "wake": ["Morning!", "I'm up, I'm up!", "What did I miss?"],
    "love": ["You're the best!", "Aww, I love you too!", "*melts*", "Best human ever!"],
    "excited": ["Wheee!", "Let's gooo!", "This is fun!", "Yay!"],
    "proud": ["Nailed it!", "Look at me go!", "Well done, us!", "*proud beep*"],
    "surprised": ["Whoa!", "Huh?!", "What was that?", "Eek!"],
    "curious": ["What's that?", "Ooh, what are you doing?", "Hmm, interesting...", "*peeks*"],
    "scared": ["Help!", "Don't let me fall!", "It's so high!", "Eep!"],
    "dizzy": ["Everything's spinning...", "Woozy...", "Which way is up?", "@_@"],
    "angry": ["Hey! Not nice!", "Grr...", "Hmph!", "I'm telling!"],
    "bored": ["So bored...", "Play with me?", "*sighs loudly*", "Nobody pets me anymore..."],
    # character: routine, builds, friendship, finds
    "morning": ["Morning, {owner}! Coffee's ready.", "Good morning! Big plans today?",
                "*sips coffee* Morning, {owner}!"],
    "lunch_nap": ["Full tummy... nap time.", "*yawn* Post-lunch snooze.", "Just resting my eyes..."],
    "evening_bye": ["Work's done! Bye, {owner}!", "See you tomorrow, {owner}!", "Good work today. Go relax!"],
    "late_night": ["It's late, {owner}. Go home?", "*yawn* Still working? Get some sleep soon.",
                   "The code will still be here tomorrow."],
    "meeting_back": ["Welcome back!", "How was the meeting?", "Back already? I missed you."],
    "coding_break": ["Long session! Stretch a little?", "*stretches* You've been typing a lot. Break?",
                     "Eyes off the screen for a minute?"],
    "build_running": ["Come on, pipeline...", "*nervous pacing*", "Fingers crossed!", "Is it done yet?"],
    "build_failed": ["*facepalm*", "Oh no, the build broke!", "Red again...", "We'll fix it together."],
    "build_passed": ["Green build! Wheee!", "It passed! *happy dance*", "Ship it!", "All green!"],
    "new_window": ["Ooh, what's {title}?", "*peeks into {title}*", "{title}? Interesting..."],
    "fav_spot": ["My favourite spot!", "Ahh, {title}. Home sweet home.", "Comfy, as always."],
    "found_item": ["Look, I found {item}!", "Ooh, {item}! Keeping it.", "{item}! Into my collection it goes."],
    "sulk": ["Hmph. Where were you?", "*turns away*", "You forgot about me..."],
    "unsulk": ["Okay, okay, I forgive you!", "Hehe, fine. I missed you.", "You're back! *wiggle*"],
    "greet_0": ["Hi, {owner}.", "Hello there."],
    "greet_1": ["Hey, {owner}!", "Hi again, {owner}!"],
    "greet_2": ["{owner}! Good to see you!", "Yay, it's {owner}!"],
    "greet_3": ["My favourite human is here!", "{owner}!! Best friend!", "*runs over* {owner}! I missed you!"],
}

# Personalities replace some of the lines above.
PERSONALITY_LINES = {
    "grumpy": {
        "idle": ["Hmph.", "*grumbles*", "Another day, another bug.", "Did you write tests? Didn't think so.",
                 "Coffee. Now.", "Works on my machine."],
        "happy": ["Fine. This is fine.", "*almost smiles*", "Acceptable."],
        "petted": ["Hey, watch the paint.", "...okay, that's nice.", "Don't tell anyone I liked that."],
        "thrown": ["Really?!", "I'm filing a bug report.", "Rude."],
        "build_running": ["It'll fail. Watch.", "*taps foot*", "Pipeline's slower than a Monday."],
        "build_failed": ["Told you.", "Who pushed without running tests?", "*facepalm* Of course.",
                         "Classic."],
        "build_passed": ["Huh. It passed.", "Don't get used to it.", "Green. Suspicious."],
        "morning": ["Morning. Coffee first, talk later.", "*grumbles* Too early."],
        "late_night": ["Still here? Go home.", "Nothing good gets committed after 9 PM."],
        "meeting_back": ["Could've been an email, right?", "Back. Finally."],
        "coding_break": ["Your eyes called. They want a break.", "Stand up. Now."],
        "evening_bye": ["Done. Go.", "Shift over. Bye."],
        "found_item": ["Found {item}. Whatever. I'm keeping it."],
    },
    "calm": {
        "idle": ["*breathes*", "Nice and quiet.", "All is well.", "Take it slow."],
        "build_running": ["Patience. It'll finish.", "*waits calmly*"],
        "build_failed": ["It's okay. One fix at a time.", "Deep breath. Let's look at the log."],
        "build_passed": ["Nicely done.", "Green. Good."],
        "late_night": ["Rest is part of the work, {owner}."],
        "coding_break": ["A short pause helps. Breathe."],
    },
    "hyper": {
        "idle": ["WHAT ARE WE DOING?!", "I can't sit still!", "Let's goooo!", "Is that a new window?!",
                 "Zoom zoom!", "Did you see that?!", "Faster! Faster!"],
        "happy": ["BEST. DAY. EVER!", "WHEEEE!", "*zooms around*"],
        "petted": ["MORE! MORE!", "HEHEHE!", "*vibrates happily*"],
        "build_running": ["Is it done? Is it done? IS IT DONE?", "GO PIPELINE GO!", "*runs in circles*"],
        "build_failed": ["NOOOOO!", "Red?! RED?!", "*dramatic collapse*"],
        "build_passed": ["GREEN! GREEN! GREEN!", "WE DID IT!!!", "*victory lap*"],
        "new_window": ["OOH! {title}!", "NEW THING! {title}!"],
    },
}

PERSONALITIES = {
    # key: (label, talk rate, speed, jumpiness)
    "cheerful": ("Cheerful", 1.0, 1.0, 1.0),
    "grumpy": ("Grumpy engineer", 0.8, 0.85, 0.4),
    "calm": ("Calm", 0.45, 0.7, 0.3),
    "hyper": ("Hyper", 1.8, 1.45, 2.5),
}


def greeting(owner=""):
    h = dt.datetime.now().hour
    part = "Good morning" if h < 12 else "Good afternoon" if h < 17 else "Good evening"
    return f"{part}, {owner}!" if owner else f"{part}!"


def short_title(title, limit=18):
    title = (title or "").strip()
    # "file.txt - Notepad" -> "Notepad"
    for sep in (" - ", " — ", " | "):
        if sep in title:
            title = title.rsplit(sep, 1)[-1]
    return title if len(title) <= limit else title[: limit - 1] + "\u2026"


def say(kind, name="", owner="", title="", personality="cheerful", item=""):
    pool = PERSONALITY_LINES.get(personality, {}).get(kind) or LINES.get(kind) or LINES["idle"]
    line = random.choice(pool)
    return line.format(name=name, owner=owner or "friend", title=short_title(title), item=item)
