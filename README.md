<!-- Made by BUSY Bar Emulator from catalog.json. Edit it freely: once you change it, it is yours and is not made again. -->

# Throwdown

Rock paper scissors against the bar. Press Start, and while the two gloved hands count rock, paper, scissors, throw yours with a gesture: thump Start for rock, stroke the wheel for paper, click OK for scissors. On shoot both hands open on the same frame, and the winner's move plays out.

<img src="screenshots/front-1@8x.png" width="576" alt="Throwdown on a BUSY Bar: scissors beat paper: WIN!">
<img src="screenshots/front-2@8x.png" width="576" alt="Throwdown on a BUSY Bar: the count, the bar's hand sealed">
<img src="screenshots/front-3@8x.png" width="576" alt="Throwdown on a BUSY Bar: SHOOT!">
<img src="screenshots/front-4@8x.png" width="576" alt="Throwdown on a BUSY Bar: a draw">
<img src="screenshots/front-5@8x.png" width="576" alt="Throwdown on a BUSY Bar: the score, 1-2">
<img src="screenshots/front-6@8x.png" width="576" alt="Throwdown on a BUSY Bar: YOU WIN! the match">
<img src="screenshots/front-7@8x.png" width="576" alt="Throwdown on a BUSY Bar: ready: OK is scissors">
<img src="screenshots/back-1@4x.png" width="480" alt="Throwdown on a BUSY Bar, the back display: the round">
<img src="screenshots/back-2@4x.png" width="480" alt="Throwdown on a BUSY Bar, the back display: change it until shoot">
<img src="screenshots/back-3@4x.png" width="480" alt="Throwdown on a BUSY Bar, the back display: the round">
<img src="screenshots/back-4@4x.png" width="480" alt="Throwdown on a BUSY Bar, the back display: the round">
<img src="screenshots/back-5@4x.png" width="480" alt="Throwdown on a BUSY Bar, the back display: the match and the stats">
<img src="screenshots/back-6@4x.png" width="480" alt="Throwdown on a BUSY Bar, the back display: you win the match">
<img src="screenshots/back-7@4x.png" width="480" alt="Throwdown on a BUSY Bar, the back display: which key is which hand">

## How to use

- **Start**: Begins a round; during the count, your hand is rock
- **Wheel turn**: During the count, your hand is paper
- **Wheel press**: During the count, your hand is scissors; held between rounds, a new match
- **Back**: Quits

Change your hand as often as you like until just before shoot: the last gesture wins, and each one plays its own sound so you know which the bar took. Nothing shows on the front until both hands open. Too slow, and the round doesn't count.

The bar plays fair: it draws its hand at random when you press Start, before you have thrown, and its cuff turns white to show it is sealed. The back display keeps a tally of every hand it has thrown. In the settings you can give it a character instead: Has a favourite (one hand half the time, a new one every match) or Copycat (your last hand half the time). Both are still random, so there is a pattern to find, not a cheat.

Settings: First to 2, 3 or 5, or Endless; Playground (1.8 s) or Quick (1.2 s) count; the bar's character; sound. Your streak, best streak and totals are kept.

The interaction, the art and the motion were designed by Fable 5.2: tools/DESIGN.md is the spec, tools/make_art.py draws every frame and checks the rules (both hands open on the same frame, nothing of the bar's hand shows early) and packs them with the BUSY Bar firmware's seq2anim encoder. The sounds are made by tools/make_sounds.py.

## Settings

Change them in the BUSY Bar's local web interface.

- **Match**: How many rounds win a match. A draw is played again. Default: First to 3.
- **Count**: How fast the bar counts rock, paper, scissors. Default: Playground (1.8 s).
- **The bar plays**: The bar always draws its hand at random before the count and never sees yours. A character only bends the odds. Default: Pure luck (1 in 3 each).
- **Sound**: The count, the throws and the results. Default: on.

## Build and install

```sh
npm ci
npm run build         # dist/dev.mortzart.throwdown.tgz
npm run app:install   # on a BUSY Bar connected over USB
```

Or open the folder in BUSY Bar Emulator and press Refresh.

## License

MIT: see [LICENSE](LICENSE).

Made for [BUSY Bar](https://busy.app).
