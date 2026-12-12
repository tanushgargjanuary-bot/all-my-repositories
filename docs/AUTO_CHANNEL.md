# An automated channel that shows what the product actually does

**Status:** the capability tracker is built and tested. The video pipeline is a
plan, not built, because there is no `ffmpeg` in the agent's sandbox and no
YouTube credentials anywhere in it. Everything marked *to build* is unverified.

---

## 1. The honest problem with "auto-advertise itself"

An AI that generates its own advertising will, without very deliberate
constraints, generate **marketing**. Content that describes features as better
than they are, rounds "sometimes" up to "always", and quietly drops the parts that
are not flattering. That is not a bug you fix later; it is the default outcome of
asking a language model to make a product look good.

So the rule for this system, before any code:

> **The video may only say what a snapshot proves, and must say what was removed.**

That is why the tracker is built first and the video second. Facts come from
files. Wording comes from a template that reads the facts. There is no step where
anything is allowed to be flattering.

## 2. What is built: the capability tracker

`tools/capability_tracker.py`

```bash
python tools/capability_tracker.py snapshot <ultron> --out snapshots/v1.json
python tools/capability_tracker.py compare  snapshots/v1.json snapshots/v2.json
python tools/capability_tracker.py narrate  snapshots/v1.json snapshots/v2.json --product Ultron
```

Verified on a real checkout of Ultron: **48 capabilities** derived from
`actions/` and `plugins/`, and on a modified copy it produced, unprompted:

```
Ultron gained media_player — Play a video from a URL on the HUD.
Ultron no longer has youtube_video (it was in actions/youtube_video.py)
```

Why it is built this way:

- **It reads files, not a maintained list.** A hand-kept feature list is wrong the
  first time somebody renames a file, and nobody notices.
- **It never reads the README.** A README is a claim; a directory listing is
  evidence.
- **`compare` produces data, `narrate` produces sentences.** Every consumer —
  the video script, the changelog, the release note — reads the same facts, so
  they cannot disagree with each other.
- **No causes are invented.** "No longer has X" is stated. "Removed because it was
  buggy" never is: the snapshot does not know that, and a narrator that guesses is
  how a channel starts lying.

Ultron is a good fit for this because it already has `core/tool_catalog.py`, which
builds its own list of capabilities from disk for exactly the same reason: *"the
catalog cannot drift away from reality"*. The tracker is the same idea, pointed at
version history instead of the current session.

## 3. The pipeline, to build

```
git push to Ultron main
   │
   ├─ snapshot capabilities ................ capability_tracker snapshot
   ├─ compare with the previous snapshot ... added / removed / changed
   ├─ decide: worth a video? .............. added or removed, not "changed only"
   ├─ build the script .................... template filled from the facts
   ├─ render ............................. captions now; voice later
   ├─ upload as unlisted ................. YouTube Data API, OAuth as the channel owner
   └─ notify the owner ................... link + the exact facts used
```

### Where it can run, and the cost

| Host | Can it render? | Cost | Catch |
| --- | --- | --- | --- |
| GitHub Actions (public repo) | yes, `ubuntu-latest` has ffmpeg | free minutes | the repo becomes public; the workflow needs a YouTube OAuth token as a secret |
| GitHub Actions (private repo) | yes | 2,000 free min/month | private-repo minutes are metered |
| Your laptop | yes | free | it must be on; not reliable |
| The existing `youtube-automation-pipeline` | it already streams with ffmpeg | free | written for live RTMP, not for uploads; would need a separate upload path |

**Recommended:** run it in this repository's Actions on a schedule and on a
dispatch from Ultron, uploading **unlisted** first. The owner promotes the good
ones. That keeps the channel honest and keeps a bad automated upload from being
public before anyone has watched it.

### The window: the first minutes of a new engine

YouTube's own policy treats *inauthentic, mass-produced or repetitive content* as
not eligible for monetisation, and a channel that uploads near-identical videos on
a loop is the example they give. A "new version" video is not that, as long as:

- one video per real change, not per commit;
- the video contains the actual screen, the actual feature, and a human voice or
  a clearly labelled synthetic one;
- removals are stated as plainly as additions.

This is not a legal opinion. It is the reason to keep volume low and content
truthful.

## 4. What "showing itself" requires, and what it honestly cannot show

| Wanted | Feasible | How |
| --- | --- | --- |
| screenshot of the new feature | yes | run Ultron on a machine, capture, crop |
| a recorded demo of the feature | yes, hard | scripted UI automation; brittle, needs a real display |
| the assistant talking about itself | yes | synthesised voice reading the fact list |
| the drawing/annotation feature on screen | yes | that feature draws on screen; record the screen while it runs |
| anything involving a real microphone, GPU or game | **no** | cannot be proven in a headless runner; do not claim it |

The last row matters: videos must not imply a capability was demonstrated when only
its file was listed. A caption saying *"added: X"* over a slide of the code is
honest. A caption saying *"watch it do X"* over a screenshot of an unrelated
screen is not.

## 5. What cannot be automated away

- **A human deciding whether a video is good.** Auto-publishing quality is how a
  channel becomes noise.
- **Music, thumbnails and titles that do not mislead.** Templates help; judgement
  does not automate.
- **The first OAuth consent.** Someone with the channel must authorise the upload
  once, in a browser. That cannot be done from here, and should not be delegated
  to an agent.
- **Telling the truth about a removal.** The tool detects it; only a human can
  decide how to say it without sounding like an excuse.

## 6. Order of work

1. ✅ capability tracker (done, tested)
2. pin a first snapshot of Ultron in this repo, and update it whenever Ultron is
   tagged — the baseline that makes "removed" possible
3. a script generator: facts → a 30–60 second script skeleton, in the owner's tone
4. a renderer using ffmpeg: captions and screenshots, no voice first
5. an upload step, unlisted, with the owner notified
6. only then: a voice, and only after the owner has approved a few by hand

Each step is separately useful, and the first two are the ones that make the rest
honest.
