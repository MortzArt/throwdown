# Throwdown: interaction, screens and art

Rock paper scissors against the bar. Two gloved hands face each other across the front display: yours comes in
from the left, the bar's from the right. **Start** begins a round, the bar counts *rock, paper, scissors*, and on
*shoot* both hands open on the same frame.

Every number, name and table here comes from `tools/make_art.py`, which checks it
(`../../.tools/venv/bin/python tools/make_art.py --spec` prints the tables of section 12 again). The same data is
in `tools/game.json` for the code to import. `tools/sheets/mock-front.png` and `mock-back.png` show every screen
described here; `tools/sheets/anim-<section>.png` show every frame.

## 1. What the design is built around

- **You throw with a gesture, not a menu.** Each hand is its own physical move on the bar, made during the count:
  thump **Start** for rock, stroke the **wheel** for paper, click **OK** for scissors. Nothing is shown on the
  front display until *shoot*, as in the playground. The other option, turning the wheel through a list of hands,
  was dropped: it needs a redraw per step (about 285 ms each, slower than the count), it puts your choice on the
  display before the reveal, and it is a menu, not a throw.
- **A redraw takes 100 to 300 ms, so nothing that has to be on a beat is drawn by JS.** The count, the reveal, the
  winner's move and the result word are all inside the animation. The code only says which section plays, and it
  starts the reveal one redraw *before* the beat (section 3).
- **One state change is one `DisplayDraw`.** `screen.ts` sends one frame at a time, so a draw that is still on its
  way delays the next. Nothing of the code's own is drawn in the 400 ms before the reveal can start.
- **The animation never touches the pips.** Rows 14..15 of x 20..51 belong to the code in every frame of every
  section (asserted). Nothing is ever drawn over anything else.
- **The bar cannot cheat, and the display says so** (section 4).

## 2. Controls

| Input | `TITLE`, `READY`, match over | `COUNT`, `OPEN` | `THROW` |
| --- | --- | --- | --- |
| **Start** `press` | begin a round | your hand is **rock** | after the result word (1600 ms): begin the next round at once. Ignored if this round decided the match |
| **Wheel** step, either way | nothing | your hand is **paper** | nothing |
| **OK** `press` | nothing | your hand is **scissors** | nothing |
| **OK** `long` | new match: the score back to 0-0 (stats stay) | nothing | nothing |
| **Back** `short` | quit | quit | quit |
| **Back** held | the firmware closes the app | | |

Why these three: a fist comes down on the big button; a flat finger strokes the wheel like a sheet of paper; the
wheel's click is the snip. Each is a different movement of the hand, so they are hard to mix up, and each gets its
own sound the moment it registers (`pick_r`, `pick_p`, `pick_s`), so you know which hand the bar took without
anything on the display.

Rules that keep the three apart:

- Only `press` of Start and OK is used. Their `release`, `short`, `long` (but for OK `long` above) and every
  `repeat` are ignored, so holding Start does nothing more.
- **Start guard:** a Start press within 250 ms of the one that began the round is the same thump, not a rock.
- **Click wobble:** OK is the wheel's own press, and a click may turn the wheel a step. A wheel step within 200 ms
  *after* an OK press is ignored. A step just *before* the press is overruled by it, because the last gesture wins.
- **Last gesture wins** until the lock: you may change your mind during the count. A gesture that changes your
  hand plays its sound.
- **A gesture for the hand you already hold does nothing**: no sound, no draw. A stroke of the wheel is a burst
  of steps, and only its first one counts.
- In `TITLE` and `READY` the wheel and a short OK do nothing: only Start begins a round.

## 3. A round

`t0` is when the `DisplayDraw` that starts the count resolves; the animation's first frame is taken to be then.
Times of the Playground count; the Quick count is in brackets.

| ms from `t0` | Front display (in the animation) | Sound | Code |
| --- | --- | --- | --- |
| before | | `seal` | Start `press`: **the bar's hand is drawn now** (section 4), then the count is drawn |
| 0 | `count` (`count_fast`) frame 0: two fists at rest | | timers start |
| 80 | the bar's cuff turns white, two glints beside it; the fists go up | | |
| 320 (240) | fists come down: **ROCK** | `beat1` | |
| 800 (560) | **PAPER** | `beat2` | |
| 1280 (880) | **SCISSORS** | `beat3` | |
| 1480 (960) | fists up, and they stay up; SCISSORS stays until 1640 (1120), as long as the other words. The section's last frame is `RAISED` | | |
| **1520 (960)** | | | **lock**: if you have thrown, draw `throw_<you><bar>` |
| 1760 (1200) | the *shoot* beat: both hands open under **SHOOT!** | `shoot` | |

- A beat's sound is played 30 ms early (a play takes about 33 ms to start).
- **The lock is 240 ms before the shoot beat**: a redraw takes about 200 ms, and the hit is the throw's second
  frame. So when you have thrown during the count, the hands open on the beat, give or take 100 ms. `shoot.snd` is
  played when the throw's draw resolves, so sound and picture stay together whatever the redraw took.
- **Nothing thrown at the lock** (`OPEN`): the count's last frame holds, fists up. The first gesture now is thrown
  at once (the reveal follows one redraw later). A wheel step waits 80 ms first, in case it is a click's wobble:
  an OK press in that time makes it scissors. 400 ms after the shoot beat the code plays `wait` (the fists
  tremble, SHOOT! blinks). 2400 ms after the shoot beat: `slow` ("TOO SLOW", `slow.snd`), the round is void, no
  score, the streak untouched, then `READY`.
- Gestures made between the Start press and `t0` count too (the draw is still on its way).
- After the lock nothing can change: your hand and the bar's are both fixed before either is shown.

### The throw (`throw_<you><bar>`, 2880 ms)

`t1` is when its draw resolves.

| ms from `t1` | Frame | Front display | Sound | Code |
| --- | --- | --- | --- | --- |
| 0 | 0 | `RAISED`, as the count left it | `shoot` | |
| 40 | 1 | **the hit: both hands open on this one frame**, SHOOT! in white between them | | |
| 280 | 7 | SHOOT! goes; both hands stay still: time to read them | | |
| 800 | 20 | the winner's move starts: back a px, then across | | |
| 880..1000 | 22..25 | the hands meet (table below) | `smash`, `wrap`, `snip` or `bump` at its contact time | |
| **1600** | 40 | **WIN!** (green), **LOSE** (red) or **DRAW** (white) between the hands; the loser's hand is dimmed | `win`, `lose`, `draw` | score, pips, LED, back display: one draw. Start works again |
| 1680..1840 | 42..45 | the winner's hand hops; twinkles beside it until 2560 | | |
| 2720 | 68 | the word goes, both hands are fists at rest (`REST`) | | |
| 2880 | 72 | end | | `READY`, or the match is over |

| Move | Who | What happens | Contact |
| --- | --- | --- | --- |
| `smash` | rock beats scissors | the rock shoots across on its arm and lands on the blades (a spark); they break and the hand is knocked back | 920 ms |
| `wrap` | paper beats rock | the paper slides over the rock and covers it; the rock kicks once underneath (it shows between the fingers), and is dim when the paper goes home | 920 ms, covered until 1200 |
| `snip` | scissors beat paper | the scissors reach the paper's fingers and shut twice; on the second snip the paper is in two halves | 1000 and 1120 ms |
| `bump` | equal hands | both go to the middle, meet (a spark) and spring back | 880 ms |

A hand that leaves its edge keeps a three-px arm behind it, so nothing floats. A throw the bar wins is the same
drawing mirrored (asserted).

## 4. Fairness

What the code must do:

1. In the handler of the Start press that begins a round, **before anything else**, draw the bar's hand with
   `Math.random()` and store it. At that moment your hand for this round does not exist (`you = null`).
2. Never read `you` anywhere in the function that draws the bar's hand, and never draw it again in the round.
3. The opponent setting only bends the odds of that one draw (section 7). It may look at earlier rounds, never at
   this one.

What you see:

- **The seal.** 80 ms into the count the bar's cuff turns white and stays white until the hands open, and
  `seal.snd` clicks at the press: its hand is locked before you have moved. The back display says `BAR  SEALED`
  from the same draw.
- **One frame for both.** Both hands open on the same frame of the same section. There is no frame where one is
  open and the other is not, and no throw differs from another before the hit (asserted in `make_art.py`).
- **Nothing to read early.** Until the winner moves, your end of the display depends only on your hand and the
  bar's end only on the bar's (asserted), and the two fists of the count are the same drawing mirrored.
- **Your hand is locked too**, 240 ms before the beat. From then on neither can change.
- **The tally.** The back display keeps `BAR THREW R 34 P 33 S 33 %` over all rounds ever played: anyone can see
  the bar's hands come out even (or, with a character chosen, exactly as lopsided as the setting says).

## 5. States

| State | Front animation | Code draws on the front | Ends when |
| --- | --- | --- | --- |
| `TITLE` | `title` (loop) | pips, if a match is on | Start press |
| `READY` | `idle` (loop) | the score in `bold`, pips | Start press; after 12 s without input: `TITLE` |
| `COUNT` | `count` or `count_fast` (one-shot) | pips | the lock |
| `OPEN` | the count's last frame; from 400 ms after the beat `wait` (loop) | pips | a gesture, or 2400 ms after the beat |
| `THROW` | `throw_<you><bar>` (one-shot) | pips, updated at 1600 ms | 2880 ms, or Start after 1600 ms (not when the match is decided) |
| `SLOW` | `slow` (one-shot) | pips | 1440 ms |
| `MATCH` (over) | `champ` or `beaten` (one-shot; its last frame stays) | pips | Start press: a new match and its first count at once. After 10 s: `TITLE` |

```
TITLE / READY -Start-> COUNT -lock, hand thrown-> THROW -> READY          (the usual round)
                             -lock, no hand----> OPEN -gesture-> THROW
                                                      -2400 ms-> SLOW -> READY
THROW -Start after the result-> COUNT                                    (no waiting between rounds)
THROW -a player reaches the target-> MATCH -Start-> COUNT of a new match
any state -Back short-> save, quit
```

- App start: `TITLE` when the saved score is 0-0, else `READY` (a match is resumed).
- `title` is the legend: your hand shows rock, paper and scissors for 2 s each beside `= START`, `= WHEEL`,
  `= OK`. `READY` falls back to it after 12 s, so the controls are never far away.
- When a throw is cut short by Start, the result is already counted (it is counted at 1600 ms, not at the end).
- A round that decides the match is never cut short: Start is ignored until its throw has played to the end
  (2880 ms) and `champ` or `beaten` has started. From the banner on (320 ms into it), Start begins a new match.

## 6. Score

- **Round:** win, lose or draw. A draw scores nothing and is simply played again.
- **Match** (setting): first to 2, 3 or 5 round wins. The pips show it: one slot per win needed, yours from the
  left, the bar's from the right. **Endless** has no match and no pips, only the running score.
- **Streak:** your round wins in a row. A loss ends it; a draw or a too-slow round leaves it. **Best** is the
  longest ever.
- **Totals:** rounds won, lost and drawn; matches won and lost; how often each player threw each hand.
- **Last:** the last eight results, newest last (`W`, `L`, `D`).

### Saved (`localStorage`, one key, `throwdown`)

```json
{"v":1,"you":2,"bar":1,"streak":2,"best":7,"w":45,"l":39,"d":20,"mw":6,"ml":5,"yt":[40,31,33],"bt":[35,34,35],"last":"WLDWW","prev":"p","fav":"s"}
```

`you`, `bar`: the score of the match in play (or the endless score). `yt`, `bt`: throws of rock, paper, scissors
by you and by the bar. `prev`: your last hand (for Copycat). `fav`: the favourite of this match (for Has a
favourite). Write it when a match ends, on quit, and when `READY` has been idle for 5 s with something unsaved;
not on every round (every write rewrites flash). A changed `match` setting starts a new match.

## 7. Settings (`src/appmeta/settings.json`)

| Field | Type | Label | Options / default |
| --- | --- | --- | --- |
| `match` | enum | Match | `2` "First to 2", `3` "First to 3" (default), `5` "First to 5", `0` "Endless (just keep score)" |
| `speed` | enum | Count | `normal` "Playground (1.8 s)" (default), `fast` "Quick (1.2 s)" |
| `opponent` | enum | The bar plays | `fair` "Pure luck (1 in 3 each)" (default), `habit` "Has a favourite (1 in 2, new every match)", `copycat` "Copycat (your last hand, 1 in 2)" |
| `sound` | boolean | Sound | default `true` |

The opponent is optional, but it is what makes a second match worth playing: against pure luck there is nothing
to learn, against a character there is. All three are random and all three are drawn before the count:

- `fair`: each hand 1 in 3.
- `habit`: a favourite hand is drawn (1 in 3) when a match starts, in Endless every 5 rounds. Each round: the
  favourite with chance 1/2, each other hand 1/4. Find the favourite and play what beats it.
- `copycat`: the hand you threw the round before with chance 1/2, each other hand 1/4; 1 in 3 each in the first
  round. Play what beats your own last hand.

The label of each option states its odds, and the tally on the back display shows them coming true.

## 8. Front display, 72x16

The animation element covers the whole display at `x: 0, y: 0` and is on top (`z_index: 2`); what the code draws
has `z_index: 1`. A new section, or the same one again, needs a new element id: draw the new one first, then
clear the old.

| Columns | Rows | Whose | What |
| --- | --- | --- | --- |
| 0..19 | all | animation | your hand (a fist has x 0..14) |
| 52..71 | all | animation | the bar's hand (a fist has x 57..71) |
| 16..55 | 3..9 | animation | the count's words, between two fists: ROCK, PAPER, SCISSORS, SHOOT! (in `wait`), TOO SLOW |
| 20..51 | 3..9 | animation | between two open hands: SHOOT! (the hit), WIN!, LOSE, DRAW |
| 16..55 | 0..6 | code, in `READY` only | the score |
| 20..51 | 14..15 | code | the pips. No frame of the animation lights a px here |

During a move a hand and its arm cross the middle on rows 0..13. In `champ` and `beaten` the banner has x 22..66
(YOU WIN!) or x 5..51 (BAR WINS), rows 3..9, with twinkles on rows 0..2.

### Pips (`TITLE` with a match on, `READY`, `COUNT`, `OPEN`, `THROW`, `SLOW`, `MATCH`; not in Endless)

| Element | Id | Where | Color |
| --- | --- | --- | --- |
| Your pip `i` (0 .. target - 1) | `yp<i>` | rectangle 2x2 at `x: 20 + 3 * i, y: 14` | won `#FFC421FF`, not yet `#6B5210FF` |
| The bar's pip `i` | `bp<i>` | rectangle 2x2 at `x: 50 - 3 * i, y: 14` | won `#35D0FFFF`, not yet `#14506BFF` |

First to 5 fills x 20..33 and x 38..51. A won pip is the same element drawn again in the bright color.

### Score (`READY` only)

| Element | Id | Where | Color |
| --- | --- | --- | --- |
| Your score | `sy` | text, font `bold`, `y: -2` (glyphs on rows 0..6), `align: top_right`, its last column at x 32 | `#FFC421FF` |
| The dash `-` | `sd` | text, font `bold`, `y: -2`, `align: top_mid`, `x: 36` | `#8A8A9AFF` |
| The bar's score | `sb` | text, font `bold`, `y: -2`, `align: top_left`, `x: 40` | `#35D0FFFF` |

Two digits each fit (x 20..32 and 40..52). Above 99 show 99; the back display has the real number. Remove the
three elements in the draw that starts a count.

### What is drawn when

| Event | Elements that change | Requests |
| --- | --- | --- |
| Start begins a round | animation -> `count`; `sy`, `sd`, `sb` removed; back lines | 1 draw (+ clear of the old ids) |
| A gesture that changes your hand, more than 400 ms before the lock | back `b_r2` only | 1 draw |
| A gesture later than that | nothing (its sound only) | none |
| Lock with a hand, or a gesture in `OPEN` | animation -> `throw_*`; back hands | 1 draw (+ clear) |
| 400 ms after the beat, nothing thrown | animation -> `wait`; back `b_r2` | 1 draw (+ clear) |
| Result word (1600 ms) | one pip; back result lines; LED | 1 draw |
| Throw over | animation -> `idle`, score back; or -> `champ` / `beaten` | 1 draw (+ clear) |

## 9. Back display, 160x80, gray

Everything stays in x 0..136. Text colors: bright `#FFFFFFFF`, plain `#AAAAAAFF`, quiet `#777777FF`. Lines of
`small` are at y 39, 49, 59 and 69. The pictures: yours are the bright hands, the bar's the gray ones.

### `TITLE`, `READY`, `COUNT`, `OPEN`, `SLOW`: the legend and four lines

| Element | Id | Where |
| --- | --- | --- |
| The legend | `b_leg` | image `images/back_legend.png` (136x36), `x: 0, y: 0`, `align: top_left`: rock, paper, scissors, and under them START, WHEEL, OK |
| Line 1 | `b_l1` (and `b_r1`, `align: top_right`, `x: 136`) | font `small`, `x: 0, y: 39` |
| Line 2 | `b_l2`, `b_r2` | `y: 49` |
| Line 3 | `b_l3` | `y: 59` |
| Line 4 | `b_l4` | `y: 69` |

| State | Line 1 | Line 2 | Line 3 | Line 4 |
| --- | --- | --- | --- | --- |
| `TITLE`, `READY` | `MATCH 2-1` bright, right `FIRST TO 3` plain (Endless: `SCORE 12-9`, `ENDLESS`) | `STREAK 2` plain, right `BEST 7` | `WON 45  LOST 39  DRAWN 20` plain | `BAR THREW R 34 P 33 S 33 %` quiet |
| `COUNT` | `BAR`, right `SEALED`, bright | `YOU`, right `?`, then `ROCK`, `PAPER` or `SCISSORS`, bright | none | `CHANGE IT UNTIL SHOOT` quiet |
| `OPEN` | as `COUNT` | `YOU`, right `THROW NOW` | none | none |
| `SLOW` | `TOO SLOW` bright | `NO ROUND PLAYED` plain | none | `START = AGAIN` quiet |

The legend stays up through the count: that is when the controls are needed. Showing your own hand here before
the reveal gives nothing away (the bar's is sealed) and tells you the bar took the gesture you meant.

### `THROW` and `MATCH`: both hands

| Element | Id | Where |
| --- | --- | --- |
| Your hand | `b_hy` | image `images/back_you_<r\|p\|s>.png` (40x28), `x: 0, y: 2`, `align: top_left` |
| The bar's hand | `b_hb` | image `images/back_bar_<r\|p\|s>.png` (40x28), `x: 96, y: 2`, `align: top_left` |
| `VS` | `b_vs` | font `bold`, `x: 68, y: 8`, `align: top_mid`, quiet |
| The result | `b_res` | font `bold`, `x: 68, y: 32`, `align: top_mid`, bright: `YOU WIN`, `BAR WINS`, `DRAW`; in `MATCH`: `YOU WIN THE MATCH`, `BAR WINS THE MATCH` |
| Why | `b_l2` | font `small`, `x: 0, y: 49`, bright: `ROCK SMASHES SCISSORS`, `PAPER WRAPS ROCK`, `SCISSORS CUT PAPER`, `BOTH THREW ROCK` |
| The match | `b_l3`, `b_r3` | `y: 59`, plain: `MATCH 2-1`, right `FIRST TO 3`; in `MATCH`: `MATCHES WON 7  LOST 5` |
| The streak | `b_l4`, `b_r4` | `y: 69`, plain: `STREAK 3`, right `BEST 7`; in `MATCH`: `START = NEW MATCH` quiet |

The two hands are drawn with the throw (the same request as the front animation); `b_res` and the lines under it
come with the result word at 1600 ms.

## 10. Colors and LED

Each color of a live hand has one channel near full (asserted): on the LEDs a dark color is as good as off. The
hands are mitts in a color of their own, not skin: nobody's hand, so everybody's. Yours is warm, the bar's cold,
and they are mirror images, so the two are told apart by side and by color at once (yellow against blue also
holds for the common color-vision differences). Green, red and white are kept for the result.

The palette of the animation is in section 12. What the code draws:

| Use | Color |
| --- | --- |
| Your score, your won pips | `#FFC421FF` |
| The bar's score, its won pips | `#35D0FFFF` |
| A pip of yours not won yet | `#6B5210FF` |
| A pip of the bar's not won yet | `#14506BFF` |
| The dash of the score | `#8A8A9AFF` |

| LED (`led_notification_color`, on the result's draw) | Color |
| --- | --- |
| You win the round | `#00FF60FF` |
| The bar wins the round | `#FF2020FF` |
| Draw | `#FFB000FF` |
| You take the match (with `champ`) | `#FFD23FFF` |
| The bar takes the match (with `beaten`) | `#FF2020FF` |

No LED during the count or for a too-slow round.

## 11. Sounds

Eighteen short sounds, listed with their lengths and characters in section 12. When each plays:

- `seal`: at the Start press that begins a round.
- `beat1`, `beat2`, `beat3`: 30 ms before each beat of the count (`beats_ms`).
- `pick_r`, `pick_p`, `pick_s`: at once when a gesture gives you a hand or changes it, in `COUNT` and `OPEN`. A
  gesture that is ignored (the guards of section 2, or the hand you already hold) makes no sound, so a stroke of
  the wheel is one swish however many steps it has. They may cut a beat's knock short; that is fine.
- `shoot`: when the throw's draw resolves.
- `smash`, `wrap`, `snip`, `bump`: 30 ms before the move's contact (`contact_ms`).
- `win`, `lose`, `draw`: with the result's draw, at 1600 ms.
- `slow`: with `slow`. `champ`, `beaten`: with `champ` and `beaten`.

The three beats rise in pitch, so the fourth is felt coming; `shoot` is the loudest thing in the round.

## 12. Tables

### Sections of `throwdown.anim`

72x16, 25 fps, 1104 frames, 18 colors, 46020 bytes. `REST` is two fists at home; `RAISED` is both fists up (a px
back, two up) with the bar's cuff white.

| Section | Frames (first..last) | Count | Length | Kind | Starts on | Ends on | Bytes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `title` | 0..149 | 150 | 6000 ms | loop | REST |  | 2314 |
| `idle` | 150..209 | 60 | 2400 ms | loop | REST |  | 1254 |
| `count` | 210..253 | 44 | 1760 ms | one-shot | REST | RAISED | 4153 |
| `count_fast` | 254..283 | 30 | 1200 ms | one-shot | REST | RAISED | 3528 |
| `wait` | 284..299 | 16 | 640 ms | loop | RAISED |  | 1639 |
| `throw_rr` | 300..371 | 72 | 2880 ms | one-shot | RAISED | REST | 2555 |
| `throw_rp` | 372..443 | 72 | 2880 ms | one-shot | RAISED | REST | 3009 |
| `throw_rs` | 444..515 | 72 | 2880 ms | one-shot | RAISED | REST | 2914 |
| `throw_pr` | 516..587 | 72 | 2880 ms | one-shot | RAISED | REST | 2997 |
| `throw_pp` | 588..659 | 72 | 2880 ms | one-shot | RAISED | REST | 2737 |
| `throw_ps` | 660..731 | 72 | 2880 ms | one-shot | RAISED | REST | 3342 |
| `throw_sr` | 732..803 | 72 | 2880 ms | one-shot | RAISED | REST | 2898 |
| `throw_sp` | 804..875 | 72 | 2880 ms | one-shot | RAISED | REST | 3307 |
| `throw_ss` | 876..947 | 72 | 2880 ms | one-shot | RAISED | REST | 2959 |
| `slow` | 948..983 | 36 | 1440 ms | one-shot | RAISED | REST | 1589 |
| `champ` | 984..1043 | 60 | 2400 ms | one-shot | REST | its own last frame | 2238 |
| `beaten` | 1044..1103 | 60 | 2400 ms | one-shot | REST | its own last frame | 2197 |

The section of a throw is `throw_` + your hand + the bar's hand (`r`, `p`, `s`): `throw_sp` is your scissors
against its paper. Every section is the whole display. Motion is drawn in held poses: a frame that changes
nothing costs five bytes, and a section's first frame is stored whole, which is why every section starts on one of
the two plain frames.

### Cues

| Section | Cue | ms from the section's first frame |
| --- | --- | --- |
| `count` | `seal_ms` | 80 |
| `count` | `beats_ms` | 320, 800, 1280 |
| `count` | `shoot_ms` | 1760 |
| `count` | `lock_ms` | 1520 |
| `count` | `end_ms` | 1760 |
| `count_fast` | `seal_ms` | 80 |
| `count_fast` | `beats_ms` | 240, 560, 880 |
| `count_fast` | `shoot_ms` | 1200 |
| `count_fast` | `lock_ms` | 960 |
| `count_fast` | `end_ms` | 1200 |
| `throw` | `hit_ms` | 40 |
| `throw` | `shout_end_ms` | 280 |
| `throw` | `move_ms` | 800 |
| `throw` | `contact_ms` | smash 920, wrap 920, snip 1000, bump 880 |
| `throw` | `result_ms` | 1600 |
| `throw` | `rest_ms` | 2720 |
| `throw` | `end_ms` | 2880 |
| `wait` | `nudge_after_shoot_ms` | 400 |
| `wait` | `give_up_after_shoot_ms` | 2400 |
| `slow` | `word_ms` | 120 |
| `slow` | `rest_ms` | 1280 |
| `slow` | `end_ms` | 1440 |
| `match` | `banner_ms` | 320 |
| `match` | `end_ms` | 2400 |

Input times (`input` in `game.json`): `lock_lead_ms` 240, `start_guard_ms` 250, `wheel_after_ok_ms` 200,
`wheel_hold_ms` 80, `quiet_before_lock_ms` 400.

### Palette of the animation

| Color | Use |
| --- | --- |
| `#FFFFFFFF` | the count's words, SHOOT!, DRAW, the bar's sealed cuff, the heart of a spark |
| `#FFE27AFF` | sparks, twinkles, dust, YOU WIN!, the legend's = |
| `#FF4FA0FF` | your cuff, SHOOT! while it blinks |
| `#4DFF88FF` | WIN! |
| `#FF4040FF` | LOSE, TOO SLOW |
| `#FFC421FF` | your mitt |
| `#FF8A1EFF` | your shade, and the arm |
| `#FFF0A8FF` | your shine |
| `#C8780FFF` | your mitt after losing the round |
| `#8A4A08FF` | your shade after losing |
| `#A8306AFF` | your cuff after losing |
| `#35D0FFFF` | the bar's mitt |
| `#2A7BFFFF` | the bar's shade, and the arm |
| `#C4F2FFFF` | the bar's shine |
| `#9B6BFFFF` | the bar's cuff |
| `#1E78C8FF` | the bar's mitt after losing the round |
| `#143C8AFF` | the bar's shade after losing |
| `#5A3CA8FF` | the bar's cuff after losing |

### Pictures

| File | Size | What |
| --- | --- | --- |
| `src/images/back_legend.png` | 136x36, gray + alpha | rock, paper, scissors at 2x, and START, WHEEL, OK under them |
| `src/images/back_you_r.png`, `_p`, `_s` | 40x28, gray + alpha | your hand at 2x, pointing right, bright |
| `src/images/back_bar_r.png`, `_p`, `_s` | 40x28, gray + alpha | the bar's hand at 2x, pointing left, gray |
| `src/images/icon_source.png` | 16x16 RGBA | your fist and the bar's, knuckle to knuckle, a spark over them |

The back pictures use only the 16 grays and alpha 0 or 255 (asserted).

### Sounds

| File | Length | When | Character |
| --- | --- | --- | --- |
| `seal.snd` | 90 ms | Start begins a round: the bar's hand is drawn and sealed | a small latch closing: one dry click with a short metallic tail |
| `beat1.snd` | 70 ms | ROCK, the first beat of the count | a wooden knock, low |
| `beat2.snd` | 70 ms | PAPER, the second beat | the same knock, a tone higher |
| `beat3.snd` | 70 ms | SCISSORS, the third beat | the same knock, another tone higher |
| `pick_r.snd` | 60 ms | Start pressed during the count: your hand is rock | a short low thud, a fist on a table |
| `pick_p.snd` | 80 ms | the wheel turned during the count: your hand is paper | a soft swish of noise, a sheet turned over |
| `pick_s.snd` | 60 ms | OK pressed during the count: your hand is scissors | one bright metallic snip |
| `shoot.snd` | 160 ms | the hands open (the hit of a throw) | a punchy slap with a bright accent on top: the loudest sound of the round |
| `smash.snd` | 180 ms | rock lands on scissors | a heavy crunch: a thump with broken metal in it |
| `wrap.snd` | 220 ms | paper lands on rock | paper rustling down and a muffled thump |
| `snip.snd` | 220 ms | scissors cut paper | two quick metallic snips, 120 ms apart |
| `bump.snd` | 120 ms | equal hands meet | a dull rubbery bonk |
| `win.snd` | 350 ms | WIN! comes on | three quick rising notes, bright |
| `lose.snd` | 350 ms | LOSE comes on | two falling notes, soft and round, not harsh |
| `draw.snd` | 200 ms | DRAW comes on | the same note twice, level |
| `slow.snd` | 300 ms | TOO SLOW | a slide down, a deflating whistle |
| `champ.snd` | 900 ms | you take the match | a small fanfare: four rising notes and a held last one |
| `beaten.snd` | 700 ms | the bar takes the match | three falling notes, the last one long and wobbling |

## 13. To check on the bar

These are assumptions the emulator or the hardware has to confirm; each has a number in `game.json` to turn.

1. **When the animation starts** against the moment its `DisplayDraw` resolves. The beats' sounds and the lock
   are timed from the resolution. If the picture runs ahead of the sounds or behind them, shift them all by one
   offset; if redraws are slower than 200 ms, raise `lock_lead_ms`.
2. **Click wobble:** whether pressing OK ever turns the wheel a step. If it never does, set `wheel_after_ok_ms`
   and `wheel_hold_ms` to 0, and a late paper is thrown 80 ms sooner.
3. **The dim colors of a hand that lost** (`#C8780F`, `#1E78C8` and their shades) may be too dark on the real
   LEDs. They only have to read as "dimmer than the winner"; they are four constants in `make_art.py`.
4. **`await_previous_end`** on the animation element might hand the count over to the throw on an exact frame. It
   is not used here (it is untested with the new-id rule); the lock's 240 ms does the same job within a redraw.
5. **`align: top_right` and `top_mid`** for the score: check with a screenshot that your score ends at x 32 and
   the dash is centered on x 36; shift `x` by one if not.
6. **The LED color**: whether it stays lit after the result's draw or has to be cleared by the next one.
7. **Two sounds at once**: a `pick_*` during a beat is assumed to cut the beat's knock, not to queue behind it.
8. **A one-shot that has ended keeps its last frame** on the display. `OPEN` relies on it (the count's `RAISED`
   until `wait` takes over 640 ms later) and so does the banner of `champ` and `beaten`. Morsel's sections rely
   on the same thing.
