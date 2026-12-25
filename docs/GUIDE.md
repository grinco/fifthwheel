# How to use Fifthwheel

You play and control everything on the MiniLab. The page at <http://127.0.0.1:8765> only shows
what is happening: clicking on it does nothing. To start Fifthwheel, see the
[README](../README.md#play).

## Open the page

While Fifthwheel runs on Linux, a small wheel is in the tray, near the clock.

| To | Do this |
|---|---|
| Open the page in its own window | Click the wheel. Each click opens another window |
| See whether the MiniLab is connected | Point at the wheel |
| Stop Fifthwheel | Right click the wheel and choose "Quit Fifthwheel". If it starts by itself, it is back after the next login |

The page makes itself smaller when the window is small, so that everything fits; to change the size yourself,
hold Ctrl and press minus, plus, or 0 to go back. In a very low or narrow window it scrolls instead, and also
when you make it larger than the window.

No wheel? Fifthwheel works the same without it: open <http://127.0.0.1:8765> in a browser.

### The page as an app

You can also give the page its own place among your apps. Fifthwheel must be running, then and each
time you open the app: the app is only the page.

- **Chrome:** open <http://127.0.0.1:8765>, then the three dots, "Cast, save and share" and "Install
  page as app". An icon for it may also be at the end of the address bar.
- **Safari on a Mac** (macOS Sonoma or newer): open the page, then File and "Add to Dock". Fifthwheel
  must run on the same Mac, where [not everything works](../README.md#on-a-mac).

## Stop everything

**Tap the Shift key twice**: once for the menu, and once more while the menu is on the page. The beat, the chords, the loop,
the keys and their echo stop at once, and so does a round in Lessons. If nothing plays, only the menu closes.

- **A recording goes on.** So do the focus timer and a call. No mute and no volume changes.
- **The loop is not lost.** Pad 14 starts the beat and the loop again.

## The five things that are hard to guess

| To | Do this |
|---|---|
| **Open the menu**, for another mode and more | Tap Shift and let go. Then press a pad within 5 seconds |
| **[Stop everything](#stop-everything)** | Tap Shift twice |
| **Switch chords between sticky and hold** | In Jam, tap dial 1: press it down and let go at once |
| **Mute the microphone** | Tap dial 9, in any mode |
| **Mute anything else** | Hold dial 9 down and press a pad |

Only dials 1 and 9 can be pressed. They are the first dials of the two rows. The last line of the page
repeats what Shift, dial 9 and the bank button do, and the last line of the Jam panel says what a tap on dial 1 does.

**Lights and cards match.** The 16 cards at the bottom of the page are the 16 pads. The MiniLab
has only 8 real pads. **For pads 9-16, press the bank button first**, labelled "Pad 1-8 / 9-16". Then
the first pad is 9 and the last is 16. Press it again to go back to 1-8.

## Switch modes

![The menu in Jam: Tracks on pad 1, Lessons on pad 2, Call on pad 3, Code on pad 4, Bass on pad 5, Repeat on pad 6, Record on pad 7 and Effects on pad 8](images/menu.png)

1. Tap Shift and let go. The page shows the menu.
2. Press pad 1 for Jam, 2 for Lessons, 3 for Call or 4 for Code. In the other bank, use pads 9-12.
   If you are in Jam already, pad 1 opens Tracks, and from Tracks it goes back to Jam.

The menu has more pads. The other bank has the same ones, from 9 on:

| Pad | Does |
|---|---|
| 1, in Jam | Opens [Tracks](#tracks-build-a-song-in-layers), where you build a song with a loop, and goes back to Jam |
| 5, in Jam | [Bass](#add-a-bass) on or off |
| 6, in Jam | [Repeats the chords](#let-the-chords-repeat), or stops that |
| 7, in Jam | [Records what you play](#record-your-jam), or stops that |
| 8, in every mode | Effects: [the equaliser](#the-equaliser), [a room or an echo](#add-a-room-or-an-echo), [tuning for your voice](#sing-in-tune), and back |

During a call in Meet or Slack, Tracks and Effects do not open, if you use the Chrome extension.

**Shift, let go, then the pad.** Do not hold Shift while you press a pad or a key: the MiniLab then changes its own settings, and pads or keys
may do the wrong thing or nothing. If that happened, hold Shift and press the first pad, to go back to memory 1 of the MiniLab. For the keys, hold Shift
and press the key marked 1. Or unplug the MiniLab and plug it in again, which also brings back memory 1. This is from Arturia's manual, and nobody has tried it with Fifthwheel yet.

**Dial 1 opens the menu too:** hold it down for half a second, without turning it. Then you have 2 seconds to press a pad.

The menu closes by itself, and you stay in the mode you were in. The name of the mode is at the top
left of the page.

## Try the new things

Ten steps, in this order. Each builds on the one before. If something goes wrong, tap Shift twice and go on from step 2.
**The cards on the page tell you which pads you have.** If a pad does not do what its step says, press the bank button and try again.

| | Do this | What you hear or see |
|---|---|---|
| 1 | In Jam, press the bank button, then pad 14, "Start beat". That is the sixth pad. After a few bars, tap Shift twice | Drums. The first tap shows the menu, the second one stops the drums |
| 2 | Tap Shift, then press the sixth pad, "Repeat" | Drums and chords that change by themselves. The page names the next chord |
| 3 | Tap Shift, then press the fifth pad, "Bass: off" | Low notes join in. The line above the dials says "with bass" |
| 4 | Tap Shift, then press the eighth pad, "Effects". With the bank for pads 1-8, press pad 3, "Reverb". If its card then says "Off", press it again. Play some keys | Each note fades away slowly, as in a room. Pad 3 turns it off and on, to compare |
| 5 | Press pad 1, "Equaliser", until its card says "On". Press the bank button, then pad 10, "More bass". This is for Linux only | More bass in everything you hear, and all of it a little softer. The page shows the curve |
| 6 | Tap Shift and press the first pad, "Jam". Do it again, now for "Tracks". With the bank for pads 9-16, press pad 12, "Loop: empty". Wait for "Loop: recording", play a short tune on the keys, and press pad 12 again | At the end of the bar, your tune comes round again by itself. The card says "Loop: playing" |
| 7 | Press pad 15, "Verse" | The page counts the bars. Then a drum fill, and the chorus: other chords, busier drums. Your tune is silent, because it belongs to the verse |
| 8 | Hold pad 15 until its card begins with "Song". Play along on the keys | The page says in how many bars the song begins. Then a whole song plays. The boxes on the page show the part you are in. It ends by itself, on one last chord |
| 9 | Now your voice, on Linux only. **Put on headphones.** The top right of the page must say "Mic live": if not, tap dial 9, the one for your microphone. Tap Shift, then press the eighth pad, "Effects". With the bank for pads 1-8, press pad 2, "Tuning". Turn dial 1 slowly to your microphone | The page marks your microphone in the list, and the card of pad 2 says "On" |
| 10 | Tap Shift and press the first pad, "Jam". Do it again, now for "Tracks". With the bank for pads 9-16, press pad 11, "Repeat", and then pad 13, "Voice: record". Sing when its card says "Voice: recording", and press it again in your last bar | The card says "Voice: tuning" for a second or two. With the next round you hear yourself, in tune. Pad 13 turns the voice off and on |

If the chords stop, you pressed one of pads 1-6: do step 2 again. More about each: [repeating](#let-the-chords-repeat), [bass](#add-a-bass),
[room and echo](#add-a-room-or-an-echo), [equaliser](#the-equaliser), [Tracks](#tracks-build-a-song-in-layers), [the song](#a-verse-a-chorus-and-a-whole-song) and [your voice](#sing-in-tune).

## Jam

![Jam, playing blues in G: the wheel of fifths, the chord now playing, guitar and bass shapes, and the safe keys](images/jam.png)

**Your first jam:**

1. Press the bank button, then the sixth pad, which is now pad 14. The drums start.
2. Press the bank button again. Pads 1 to 6 each play a chord, and they all fit together.
3. Play any keys with the other hand. Wrong notes make no sound.
4. Turn dial 1 for another key, or press pad 8 for another style.

### Sticky or hold

A tap on dial 1 switches between them. The line above the dials on the page says which is on.

| | Press a chord pad | Let go | Press the same pad again |
|---|---|---|---|
| **Sticky chords**, at the first start | It plays | It keeps playing | It stops |
| **Held chords** | It plays | It stops | It plays again |

In both, a harder hit is louder, and another chord pad replaces the chord.

### Let the chords repeat

When the chords repeat, both hands are free for a melody on the keys.

1. Start the beat, pad 14, and play your chords over it. A new chord on the first beat of a bar works best.
   Chords from before the beat started do not count.
2. Tap Shift, then press pad 6, "Repeat". The chords go on in time with the drums.

The page says "Chords repeat" and which chord comes next.

- **No chords of your own yet?** Do only step 2. You hear a ready-made round of the style, such as the
  twelve-bar blues, and the beat starts by itself.
- **You made a mistake?** Play the round twice in a row without one. Only that part repeats.
- **To play the chords yourself again,** press any chord pad.
- **To stop repeating** and keep the beat, tap Shift and press pad 6 again. Pad 14 stops the beat and the chords.
- **In Tracks,** pad 11 does the same as pad 6 of the menu.
- Another key, beat, tempo or a drum fill works as always. A new key begins with the next chord. In another style, your own
  round keeps its pads, and a ready-made one changes to the round of that style.

### Tracks: build a song in layers

![Tracks: the drums play, the bass and the chords go with them, and a second layer of a loop of two bars is being recorded](images/tracks.png)

In Jam, tap Shift, then press pad 1, "Tracks". The music goes on, and pads 9 to 16 now do something else.
To go back, tap Shift and press pad 1 again, "Jam". That stops nothing either.

**Your first loop:**

1. Press the bank button for pads 9-16, then pad 12, "Loop: empty". You hear four clicks, and then the drums.
2. Play a short tune on the keys. Start with the drums, right after the clicks.
3. In the last bar of your tune, press pad 12 again. At the end of the bar, the tune comes round again by itself.
   Up to one beat late is fine too.
4. To play something over it, press pad 12. It waits for the next bar. Play, for as many rounds as you like, and press pad 12 when you are done.

| Control in Tracks | Does |
|---|---|
| Pads 1-8 | The chords and styles, as in Jam |
| Pad 9 | Drums on or off. They still count while you do not hear them |
| Pad 10 | [Bass](#add-a-bass) on or off |
| Pad 11 | [Repeat the chords](#let-the-chords-repeat), or stop repeating |
| Pad 12 | The loop: record it, or play another layer |
| Pad 13 | [Your voice](#sing-in-tune): record it, or turn it off and on. Hold it to sing again |
| Pad 14 | Start or stop the beat, and the loop with it |
| Pad 15 | Press: to the chorus, or back to the verse. Hold: play [a whole song](#a-verse-a-chorus-and-a-whole-song) |
| Pad 16 | Press: take the last layer away. Press again: bring it back. Hold for 2 seconds: clear the whole loop and your voice |
| Dials 1-5 | As in Jam |
| Dial 6 | The bass, softer or louder than the drums |
| Dial 7 | Volume of the loop. Turn it down for a loop that you do not want to hear now |

- **The cards say what the loop does,** and the page has a line that says what to do next.
- **A loop has 1, 2, 4, 8 or 16 bars.** Play three bars, and the fourth stays empty.
- **You need not be exact.** Each note moves a little towards the beat.
- **It follows dial 1 and the styles.** In another key the loop moves along, so it still fits.
- **Another mode silences the loop, but keeps it.** Pad 14 in Jam plays it again. When Fifthwheel stops, it is gone, so
  [record your jam](#record-your-jam) to keep it.
- **No drums in Jam?** If "drums off" is in the line above the dials, press one of the beat pads.

### A verse, a chorus and a whole song

![Tracks while a whole song plays: seven boxes for its parts, two done, the chorus now, and the next verse after it](images/song.png)

A song has a verse and a chorus, and Fifthwheel can play both. Each has its own chords, its own loop and its own version of the beat.

**The quick way:** tap Shift, then press pad 1 for Tracks. Hold pad 15 for half a second. You hear four clicks, and then a whole song plays by itself: verse, verse, chorus, verse, verse,
chorus, chorus. It ends on the home chord. Play over it on the keys. A press of pad 15 leaves the song, and the part you are in goes on.

**Step by step:**

1. Play your chords over the beat, once round. That is your verse. Or play nothing, for ready-made chords.
2. Press pad 15. When the round is over, the drums play a fill and the chorus begins. The page says in how many bars. Changed your mind? Press it again.
3. The chorus has other chords, busier drums, and is a little louder. Press pad 15 again to go back to the verse.
4. Hold pad 15 to hear it all as a song.

- **Make the chorus your own:** while it plays, play other chords, and press pad 11 to repeat them. A loop that you record there belongs to the chorus.
- **Pad 16 takes away layers only from the part you hear.** The other part keeps its loop, and [your voice](#sing-in-tune) if you sang it there.
- **A chord pad stops the song,** because then you play the chords.
- **Your verse and chorus stay** when the beat stops, or in another mode. When Fifthwheel stops, they are gone.

### Add a bass

In Jam, tap Shift, then press pad 5. "Bass: off" was on it, and now a bass line plays with the beat.
Do the same again to turn the bass off. In [Tracks](#tracks-build-a-song-in-layers), pad 10 does it too.

- **It needs the beat and a chord.** With no beat or no chord, there is no bass.
- **It follows your chords,** and also the ones that repeat. A new chord gets its bass note at once, also in the middle of a bar.
- **Each beat has its own bass line,** and the busier version of a beat has a busier one.
- **Dial 3** is the volume of the drums and the bass together. In Tracks, dial 6 is the bass alone. Dial 4 is only the chords, so with a guitarist you can turn those down.
- The page says "with bass" in the line above the dials. Fifthwheel remembers the choice for the next start.

### Record your jam

1. Tap Shift, then press pad 7, "Record". The page says "Recording" and for how long.
2. Play.
3. Tap Shift and press pad 7 again. The page shows the name of the file.

The files are in the folder **Fifthwheel inside your Music folder**. Each is named after the day and time it began, such as
`Fifthwheel 2026-12-25 14.30.05.wav`. Open one with any music player, or drag it into GarageBand.

- **Only Fifthwheel is recorded:** the chords, keys, drums, bass, loop and [the voice you sang in Tracks](#sing-in-tune). Else the microphone, a call, other apps and a real guitar
  in the room are not.
- **The volume of dial 16 and the mute do not change the file.** Dials 3, 4 and 5 do, and dials 6, 7 and 8 of Tracks.
- **Going to another mode ends the recording,** and so does a call that opens Call mode, or unplugging the MiniLab. The file is
  saved each time. To go on, start a new one.
- **It ends by itself after 60 minutes,** or when the disk is almost full. The page then says so. One minute takes
  about 12 MB and a full hour 690 MB, so delete the files you do not need.

### Sing, in tune

![Tracks while you sing: the page says Recording your voice, the card of pad 13 says Voice: recording, and drums, bass, chords and a loop play](images/voice.png)

Fifthwheel records your voice with the beat, pulls each note into tune, and plays it round after round. This is for
Linux. It records first and tunes afterwards, so you do not hear yourself changed while you sing.

**Put on headphones.** Without them the microphone also hears the music.

1. Tap Shift, then press pad 8 for Effects. Press pad 2 for **Tuning**.
2. Turn dial 1 to your microphone. It is "Off" after every start. The top right of the page must say "Mic live": if not, tap dial 9.
3. Tap Shift, then press pad 1 for Tracks. Press the bank button for pads 9-16, then pad 13. If the beat is off, it counts one bar first.
4. Sing when the pad stops blinking. Press pad 13 again in your last bar. A take is at most 16 bars or a minute.
5. After a second or two it plays with the next round.

- **Pad 13** then turns the voice off and on. **Hold it** to sing it again. The old take stays until the new one is ready.
- **Dial 8** in Tracks is its volume.
- **In a song with a verse and a chorus,** your voice stays in the part you sang it in, and is silent in the other one. If you still sing when the part ends, the take ends there and is kept. There is one
  voice: a new take in the chorus replaces the one of the verse.
- **The microphone is open only for the take.** Every page says "Recording your voice" while it is. A call, another program that uses a
  microphone, a muted microphone, another tempo or another mode ends the take, and the card says why.
- When you record your jam, your voice is in it. What you really sang is saved next to it, as "voice 1", "voice 2" and so on.

![The effect Tuning: a list of two inputs with the microphone chosen, the notes of the key, and the ready-made setting In tune](images/tuning.png)

In Tuning:

| Control | Does |
|---|---|
| Pad 2 | Tuning on or off, after a second or two |
| Pad 7 | All effects off or on. Off plays what you really sang, from the next bar on |
| Pads 9-14 | Ready-made: Natural, In tune, Robot, With the chords, My melody, One-note robot |
| Dial 1 | The input |
| Dial 2 | Which notes: of the key, of the chord, of the loop you played, or the last key you pressed |
| Dial 3 | From natural to robot |
| Dial 4 | Moves the voice, if it comes in too early or too late |

**To sing a melody that you played:** play it as a loop first (pad 12 of Tracks), then sing over it with "My melody".

If you change the tempo, the voice is silent until you go back. The card says "Sung at 92 BPM". In a key that is far away it
is silent too.

### Add a room or an echo

Tap Shift, then press pad 8, "Effects". What you play goes on. The same way brings Jam back.

1. Press pad 3 for **Reverb**, the sound of a room, or pad 4 for **Echo**, which repeats each key more softly.
2. Press the same pad again to turn it on, and once more to turn it off and compare.
3. Pads 9-16 have ready-made settings, such as "Small room" and "Big hall". Or turn dials 1-4. The page names them.

- **Pad 7 turns all effects off** and on again. Off is exactly the sound without them, and keeps your settings.
- **Reverb** changes the keys and chords. The drums get a little, and the bass nothing extra, so that it stays clear.
- **Echo** follows the tempo of the beat. It repeats only the keys. After a turn of the tempo, the next key has the new time.
- **Even out and Warmth,** pads 5 and 6, "Only the voice" and the Voice dial are for the voice that you recorded in Tracks. You hear a change of these after a second or two.
- **A recording has the reverb and the echo too.**
- An effect does not make the music noticeably louder: the keys are turned down a little to make up for it.

### All controls in Jam

| Control | Does |
|---|---|
| Pads 1-6 | The chords of the key and style. The pad of the home chord says "Home" |
| Pads 7 and 8 | Previous or next style: folk, rock, blues, country, funk, jazz |
| Pads 9-12 | Choose a beat. Press the same pad again for its busier version, and again for the simple one |
| Pad 13 | Drum fill to the end of the bar, while the beat plays |
| Pad 14 | Start or stop the beat |
| Pad 15 | Tap two or more times to set the tempo |
| Pad 16 | Next instrument for the keys |
| Shift | Tap: the menu, for another mode, Tracks, the bass, to repeat the chords or to record. Twice: [stop everything](#stop-everything) |
| Dial 1 | Turn: another key. Tap: sticky or held chords. Hold: the menu |
| Dial 2 | Tempo |
| Dials 3, 4 and 5 | Volume of the drums with the bass, the chords and the keys |
| Dial 6 | Tone: warm, clear or bright |
| Dial 7 | Strum: how fast the notes of a chord follow each other |
| Dial 8 | Colour: bare, full or seventh chords |

**The beats:** every style has four of its own, and pad 9 has the most typical one. The white card says
which one is on and which version, such as "Shuffle: busier". A new beat or style starts with the simple
version. Every fourth bar ends a little differently, as a drummer would play it. The tempo stays yours.

| Style | Pad 9 | Pad 10 | Pad 11 | Pad 12 |
|---|---|---|---|---|
| Folk | Brushes | Shaker | Stomp | Ballad |
| Rock | Rock | Driving | Half-time | Toms |
| Blues | Shuffle | Slow 12/8 | Texas | Rumba |
| Country | Train | Two-step | Shuffle | Ballad |
| Funk | Funk | Late snare | Disco | Half shuffle |
| Jazz | Swing | Ballad | Bossa | Two-feel |

The touch strips never do anything, because bending could turn a safe note into a wrong one.

### With a guitarist or bass player

Open <http://127.0.0.1:8765/guitar> on a second monitor or in a second window of the same computer.
It shows the chord, its shape and the capo, large enough to read from a distance.
In Lessons it shows the chords of the song, and the bass line of Practice as a tab.

![The page for guitar and bass during Practice of Riptide: play G now, then C in 3, the guitar shape, the bass tab and the whole round](images/guitar.png)

**On a tablet or a phone** in the same network. This is off until you turn it on:

1. Put this at the top of `~/.config/fifthwheel/config.toml`, above any `[dials...]` section, and start Fifthwheel again:

   ```toml
   tablet = true
   ```

2. Click "Open to your network" at the bottom of the page, and scan the QR code with the tablet.
3. Keep the page as a bookmark. The address stays the same until your computer gets another number in the network.

The tablet shows Jam and Lessons, and nothing about calls, Claude Code or other apps. It cannot change anything. For the main page
instead of the one for guitar and bass, remove `guitar` from the end of the address. Whoever has the address can look, so do not show
the QR code in a call, and leave this off in a network of strangers.
If the tablet finds nothing, a firewall may block its port, the number after the `:` in the address.

With a real bass player, turn off [the bass](#add-a-bass) of Fifthwheel, in Practice with pad 16. This page says "with bass" while it is on.

## Lessons

![Lessons: the song Riptide, its four steps, the chords in a row, and a counter that says Am in 4](images/lessons.png)

Eighteen popular songs, as simplified chords. The song waits for you, so take your time.

1. Choose a song with pads 7 and 8. The easiest come first, and the page says which one you are on,
   such as "Song 3 of 18". From the first song, pad 7 goes straight to the last.
2. If you do not know it, press Listen, pad 13 (the bank button brings pads 9-16). You hear one
   round, with the drums. Any chord pad, key, or press of pad 13 or 14 stops it, and you start the
   round from its first chord.
3. Press the pad that blinks. The page also says which chord comes next.
4. Play a round with every chord right, and the next step begins. After a mistake the song goes on, and
   at the end you play the round once more.

| Step | You play |
|---|---|
| Pads, pad 9 | The chords, one pad each, at your own speed |
| Beat, pad 10 | The same, in time with the drums |
| Root, pad 11 | The lowest note of each chord, on the keys |
| Chords, pad 12 | All the notes of each chord, on the keys |

Enter Sandman and Smells Like Teen Spirit use power chords, such as F5. These have only two notes.
Enter Sandman is mostly a riff, so you play its chorus.

**When to press, in the Beat step:**

1. Press the pad that blinks. It makes no chord yet, but starts 4 clicks: 1 2 3 4.
2. Press the same pad again on the next 1, when the page says "now".
3. The page counts down to the next chord: "G in 3", "G in 2", "G in 1", "G now". The circles show the
   beats of the chord you are in, and the pad to press flashes with the drums.

If you miss a change, wait for the next "now". In the other three steps nothing counts while you
play, because the song waits for you.

**Practice, pad 15: play with a band.** After 4 clicks, drums and bass play the song round after round, and you play
the chords, on the pads or on the keys. The page counts down to each chord. Every key sounds, and the marked ones are the chord. Nothing is a mistake here, and it goes on until you press pad 15 again. Pad 14, Listen, another step or another song also ends it.
It works in every step. Dial 3 is the volume of the drums and the bass.

**To practise with a guitar or a bass:** during Practice the page also shows the guitar shape and the bass tab of each chord.
Open [the page for them](#with-a-guitarist-or-bass-player) to see them large, with the next chord and the whole round.
If somebody plays a real bass, press pad 16: "Bass: off" leaves only the drums. They are simple chords and a simple bass line, not the tabs of the record.

You can go to any step with its pad. Pad 14 stops the sound and starts the round again. Dial 2
is the tempo, and dials 3, 4 and 5 are the volumes, as in Jam.

A step you have done has a tick. When all four are done, the song says "Finished" next to its title.
Pads 7 and 8 show the songs before and after it, with a tick if you have finished them.

### Add your own songs

1. Make a text file `~/.config/fifthwheel/songs.toml`, and its folder if it is not there. Copy this into it. It is the traditional
   "Skip to My Lou":

   ```toml
   [[song]]
   title = "Skip to My Lou"
   artist = "Traditional"
   key = "G"
   bpm = 100
   chords = "G G D7 D7 G G D7 G"
   ```

2. Open Lessons. If it is open already, go to Jam and back.
3. Press pad 7 until the page says "your own". Your songs come after the built-in ones, so from the first
   song one press is enough.

For another song, add another `[[song]]` part below it and change the words and numbers. To find the
chords, search the web for the title and "chords": they are the letters above the words.

| Setting | What to write |
|---|---|
| `title` | Up to 30 letters |
| `artist` | The same. You can leave it out |
| `key` | Such as `"G"`, or `"Em"` for a minor key. Usually the chord on which the song ends |
| `bpm` | The tempo, from 40 to 160, without quotes |
| `chords` | One round, up to 16 chords, of which 6 can be different. For a chord that lasts longer, write it again |
| `beats` | How many beats each chord lasts: 1, 2, 4 or 8. Leave it out for 4 |

- **Chords** can be like `G`, `Gm`, `G5`, `G7`, `Gm7` and `Gmaj7`, with `#` or `♯` for sharp and
  `b` or `♭` for flat, as in `F#m` and `Bb`. For any other, such as `Gsus4` or `G/B`, the plain `G` often fits.
- **A song that counts 1 2 3**, such as a waltz, does not work, because the drums count to 4.
- **If you make a mistake,** a yellow line in Lessons says what to correct. Your other songs still work.

## What Fifthwheel remembers

The next time Fifthwheel starts, these are as you left them:

- **Jam:** key, style, beat and its version, tempo, instrument, sticky or held chords, bass on or off, and the other dials.
- **Tracks:** the volumes of the bass, the loop and the voice, dials 6 to 8. Not the loop or the voice itself.
- **Lessons:** the song, the step, your own tempo, and the ticks.
- **Code:** the volume of its sound, and the brightness of the page.
- **Effects:** which are on, their settings, your own two curves of the equaliser, and the switch for all effects. Never the microphone you chose for your voice.
- **Focus timer:** the minutes of focus and break. It never starts by itself.
- **Meeting timer:** how many minutes before the end it warns.
- **Fifthwheel's own volume,** dial 16.

It always starts in Jam, with nothing playing and Fifthwheel not muted. A volume below 20% starts at 20%, so
that you hear something. It remembers a change within about 4 seconds, and when it stops.

To start afresh, quit Fifthwheel, delete `~/.local/share/fifthwheel/settings.json` and start it
again. The ticks are then gone too.

## Volumes and mute, in any mode

![The mixer in Jam while dial 9 is held: each pad is a channel, and the microphone is muted](images/mixer.png)

The second row of dials controls your computer's sound, whatever the mode. On a Mac dials 9, 10
and 16 work. macOS cannot mute every microphone. For one that it cannot, the page says "unknown": mute
it in the call itself.

| Dial | Volume of | To mute it, hold dial 9 and press |
|---|---|---|
| 9 | Microphone | Pad 1, or just tap dial 9 |
| 10 | Speakers | Pad 2 |
| 11 | Chrome | Pad 3 |
| 12 | Spotify | Pad 4 |
| 13 | Games | Pad 5 |
| 14 | Slack | Pad 6 |
| 15 | Every other app | Pad 7 |
| 16 | Fifthwheel: chords, keys and drums together | Pad 8 |

While you hold dial 9, a card says "On", "Muted" or "Idle". Idle means the app plays nothing now,
so there is no volume to change. You can [choose other apps for dials 11-14](../README.md#choose-the-apps-for-dials-11-14).

The top right of the page always says whether the microphone is live, muted or unknown.

### Music at its own sample rate

On Linux, your sound card can play each song at the rate it was made with, such as 44.1 or 96 kHz. After 5 seconds of silence, Fifthwheel lets
the card go, so that PipeWire can change the rate for the next song. Fifthwheel never chooses a rate.

- **It needs** PipeWire 1.6 or newer, more than one rate allowed in PipeWire's own settings, and a card that stays on while nothing plays.
  Without that, all works as before, and the music is converted.
- **Start the song when Fifthwheel has been silent for 5 seconds.** If it plays at the same time, the rate stays as it is.

## The equaliser

![The equaliser over Jam: eight bands with their curve, More bass is chosen, and the switch for all effects is on](images/equaliser.png)

It makes the bass, the voices or the highs of everything you hear louder or softer: music, films, games, calls and
Fifthwheel itself. It works on the speakers or headset in use, on Linux only. Others in a call never hear it, and it never touches your microphone.

1. Tap Shift, then press pad 8, "Effects". What you play goes on.
2. If the page shows another effect, press pad 1 to come to the equaliser. Then pad 1 turns it on and off.
3. Pick a curve on pads 9-14, or turn dials 1-8.
4. To go back, tap Shift and press pad 8 again. The equaliser stays on.

| Control | Does |
|---|---|
| Dials 1-8 | One band each, from deep bass to air. The page shows its frequency. In the middle a band changes nothing, and the dial catches there |
| Pad 1 | Equaliser on or off |
| Pad 7 | All effects on or off. "Off" keeps your settings, and the sound is then exactly as without Fifthwheel |
| Pads 9-14 | Flat, More bass, Less bass, Clear voices, Softer highs, Brighter |
| Pads 15 and 16 | Your own two curves. Hold for half a second to save the bands as they are now, tap to use them |

- **Louder bands make the rest softer.** That way nothing gets louder by itself. Turn up dial 10 if it is too soft.
- **The top of the page says "Equaliser on"** in every mode.
- **Another headset or speaker** gets the same curve. The sound stops for a moment when it changes, and when you turn the equaliser on or off.
- **At very high sample rates** (192 kHz and more) the equaliser adds a little noise. Off adds none.
- **Virtual surround and other effects of your system:** the equaliser cannot work on such a sound device, and says so.
- **A call closes the view,** so that the pads are the call's. The equaliser stays on.
- **The normal sound comes back** when Fifthwheel stops, also after a crash.

## Call

![Call mode in a Meet call: a large Muted sign, the sound devices, the minutes to the next meeting, the meeting timer, and a line that says Spotify is turned down](images/call.png)

This changes your real microphone. Mute and hold to talk work in any call on this computer, but
[not on a Mac](../README.md#on-a-mac).

| Control | Does |
|---|---|
| Pad 1 | Mute or unmute |
| Pad 2 | Hold to talk, while you are muted. Let go, and you are muted again |
| Pad 3, Meet and Slack | Camera: hold for half a second to turn it on, press once to turn it off |
| Pad 4 | In Google Meet: raise or lower your hand, if Meet is in English. In a Slack huddle: the page says that it cannot. While no call is open, shortly before a meeting: [open its page](#the-next-meeting) |
| Pad 5, Meet and Slack | Leave the call: press twice within 3 seconds |
| Dial 1 | Turn: choose the headset, the speakers or another sound device, on Linux only. Hold: the menu |
| Dial 2, Meet and Slack | How long the call should last: off, or 5 to 120 minutes |
| Dial 3 | How many minutes before the end the page warns: 1 to 15 |

- **In a call, pads 3 and 5 work only in Google Meet and in Slack huddles, and pad 4 only in Meet.** Both must be
  open in Chrome, not in Slack's own app, and need the
  Chrome extension: [install it](../fifthwheel/extension/README.md#install) once, in four steps. After that it updates itself, though not yet on a Mac. With it, pads 1 and 2 also press the mute
  button in Meet or Slack, so you see in the call that you are muted.
- **The camera, raise hand and Leave have worked in a real Meet call. A real huddle has never been tried.** Keep the mouse ready the
  first time, and look at the call itself to see whether you are muted.
- **Does it work?** Click the extension's icon in Chrome. It says whether Fifthwheel is connected, whether a call is
  open, and which buttons it found.
- **Slack must be in English.** In another language pad 1 mutes only your system microphone.
- **Leave a huddle with pad 5 or Slack's Leave button.** If you only close its window, Fifthwheel takes that for the
  end of the call, even if the huddle goes on in the Slack tab. **Slack may then still hear you**, music comes back,
  and pad 1 mutes only your system microphone.
- **With two calls open** you can only mute and turn the camera off, and that acts on both.
- **With the extension, a call in Meet or Slack opens Call mode by itself.** The mode before comes back after the
  call. To choose modes only by hand, put this at the top of `~/.config/fifthwheel/config.toml`, above
  any `[dials...]` section, and start Fifthwheel again:

  ```toml
  auto_call_mode = false
  ```

- **The meeting timer** also needs the extension, and works only in Google Meet and Slack huddles. The top of the page says
  how long the call has lasted, in every mode.
  - Set a length with dial 2, and the page says "5 minutes left." near the end, then "Time is up." and
    how far over you are. It never makes a sound, because the others could hear it.
  - The length goes back to off a minute after the call. The minutes of dial 3 are remembered.
  - Reload the page and join again within a minute, and the timer goes on. If you join another call that
    quickly, both the time and the length of the first one go on. To start from 0, wait a minute before you join.
  - If you start Fifthwheel again during a call, it counts from 0.

- **To change the sound device**, turn dial 1 until the page says "Next" behind the one you want, then
  let it rest for half a second. What plays now moves there, also in the middle of a call. The microphone, every
  mute and every volume stay as they are. Look at the volume on the page first: another device can be much louder.
  - Everything that plays on the device you leave moves along, also sound that you once put there by hand.
  - Sound on a third device stays there.
  - Unplugged and virtual devices are not in the list. If the switch fails, the page says so.
  - Some call apps have their own choice of speaker. If the call stays on the old device, choose it there.
- **With the extension, Spotify and games go down during a call in Meet or Slack**, to 20% of their volume, and come
  back about 15 seconds after it. The line above the dials says so. Turn dial 12 or 13 if you want
  another volume: it then stays, also after the call. Fifthwheel does not know about other calls. To
  switch this off, put `quiet_in_calls = false` in the same place as `auto_call_mode` above.

### The next meeting

Fifthwheel can say how long it is to your next meeting, and open the meeting's page. This is off until you
give it your calendar's secret address.

| When | You see or do |
|---|---|
| Any time, in Call mode | "Next meeting in 1 h 20 min", for the next 12 hours |
| The last 10 minutes, in every mode | The minutes, at the top of the page |
| From 10 minutes before the start until 10 minutes after it, in Call mode | Pad 4 is blue and says "Join Meet". One press opens the page in your default browser. You still click Join there |

To set it up with Google Calendar:

1. Open <https://calendar.google.com> on a computer. Click the gear, then "Settings".
2. On the left, under "Settings for my calendars", click your calendar, then "Integrate calendar".
3. Under "Secret address in iCal format", click the copy button. Take the secret one: the public address
   works only if everybody may see your calendar. No secret address there? In a calendar from work or
   school, the administrator may have switched it off.
4. Put it in `~/.config/fifthwheel/config.toml`, above any `[dials...]` section, between the quotes:

   ```toml
   calendar = "https://calendar.google.com/calendar/ical/..."
   ```

5. Make the file yours only: `chmod 600 ~/.config/fifthwheel/config.toml`
6. [Start Fifthwheel again](../README.md#play). It looks at the calendar every 5 minutes.

**Never share that address.** Whoever has it can read your whole calendar. Do not paste it into a chat, a screenshot
or an issue. If it got out, click "Reset" next to it in Google Calendar and put the new one in the file.

- **A new or moved meeting can take hours to show up,** because Google may send an older copy of your calendar.
  Google does not say how long; people report up to a day. For a meeting that was changed today, trust the calendar itself.
- **The page never shows a title, a name or a link,** so you can share your screen.
- **Pad 4 knows links to Google Meet, Zoom, Teams and Slack.** For a meeting with another link, or with none, you only see
  the time. Mute works in all of them, but the camera and leave pads work only in Google Meet and Slack huddles, and the hand pad only in Meet.
- If your default browser is not the Chrome with the extension, the call opens without it, and those pads stay dark.
- All-day events, cancelled ones and those you declined do not count.
- When two meetings overlap, pad 4 goes to the one that starts next. Its card says when that is.

## Code

![Code mode: one session is done, one is working and one needs you. The action Run tests waits for a second press, and the focus timer counts down](images/code.png)

Shows your Claude Code sessions, once you have [set it up](../README.md#claude-code-sessions).

| Control | Does |
|---|---|
| Pads 1-8 | One session each: working, needs you, done or error. Press to select it and show its window |
| Pads 9-16 | Send a ready-made prompt to the selected session: press once to check, again within 3 seconds to send |
| Dial 1 | Select a session |
| Dials 2 and 3 | [Focus timer](#focus-timer): minutes of focus and of the break |
| Dial 4 | Volume of the [sound when a session needs you](#the-sound-when-claude-needs-you), down to "Off" |
| Dial 5 | Choose the set of prompts. There are two, and you can [add your own](#add-your-own-prompts) |
| Dial 6 | Volume of the keys, the same as dial 5 in Jam |
| Dial 7 | Brightness of the page, in every mode: 80% to 100%. The page for a guitarist stays bright |
| Keys | Play the safe notes of the key and style you chose in Jam |

A prompt is sent only when the session is done and nothing is typed there. If not, the page says why.
On a Mac no prompt is ever sent, and no window is shown.

Showing the window and sending prompts work for sessions that run in tmux or GNU screen 5. In tmux,
leave copy mode first (press `q`).

### The sound when Claude needs you

When a session has waited 5 seconds for your answer, you hear one soft, short note, in every mode. Answer sooner,
and there is no sound. The page says which session it is.

- **To change the volume,** turn dial 4 in Code and let go: you hear the note once, unless something plays or you are in a call. For no sound, turn it all the way
  down, to "Off". It stays off after the next start, too.
- **There is no sound** while something plays in Jam or Lessons, while Fifthwheel is muted (hold dial 9 and press
  pad 8), in the break of the focus timer, or in a call in Meet or Slack. Fifthwheel knows about those only with the
  [Chrome extension](../fifthwheel/extension/README.md), and not about other calls: mute it there.
- **You approved a command and still hear the note?** Claude does not tell Fifthwheel about the approval. A
  command that runs longer than 5 seconds sounds once.

### Add your own prompts

1. Make a text file `~/.config/fifthwheel/prompts.toml`, and its folder if it is not there. Copy this into it:

   ```toml
   [[set]]
   name = "Writing"
   "Shorter" = "Make the last text shorter and keep the meaning"
   "Plain words" = "Rewrite the last text in short, plain sentences"
   "Check facts" = "List every claim in the last text that needs a source"
   ```

2. Open Code. If it is open already, go to Jam and back.
3. Turn dial 5 down a little, then all the way up. Your sets come after the two built-in ones, and the page says "your own".
4. Press a pad once to see its text, and again within 3 seconds to send it.

Each line below `name` is one pad, from pad 9 on: first its name, then the text to send, both in quotes. For
another set, add another `[[set]]` part below it.

| What | How much fits |
|---|---|
| Sets of your own | 6 |
| Prompts in a set | 8 |
| Name of a set or pad | 14 letters |
| Text of a prompt | 60 characters |

- **A text can hold only** the letters A to Z, capital or small, spaces, commas and full stops. It starts with a capital letter
  and ends with a letter or a full stop. Write "two" for 2, and "Do not" for "Don't". Other characters can mean
  something special to the terminal or to Claude, so commands such as `/clear` do not work.
- **Write only what does no harm** if it ends up in the wrong window.
- **If you make a mistake,** a yellow line in Code says what to correct. Its pad stays empty, and the other
  prompts keep their places. After a missing quote the whole set is missing until you correct it.

### Practise while Claude works

1. Give Claude something to do. If you send it with a pad, wait until the page says "Sent": leaving Code
   mode earlier cancels it.
2. Tap Shift, then press pad 1 for Jam or pad 2 for Lessons.
3. Play. The top of the page says what Claude does, for example "Claude: website is working, 3 min".
4. A yellow box there says "Claude needs you: website" or "Claude is done: website". Finish what you are
   playing, then tap Shift and press pad 4 to go back to Code. The box is gone once you have been there.

No sound comes while you play, and nothing stops your music. In a call in Meet or Slack the line is hidden, if you use the
[Chrome extension](../fifthwheel/extension/README.md).

### Focus timer

It counts down while you work, and then a break. You need no Claude session for it.

1. In Code, turn dial 3 to the minutes of the break, 5 to 30.
2. Turn dial 2 to the minutes of focus, 5 to 60, and let go. It starts after 2 seconds.
3. Go to any mode. The time left is at the top of the page.
4. When the focus ends, you hear two soft notes, going down, and the break starts by itself. A good moment to
   play: tap Shift, then press pad 1 for Jam or pad 2 for Lessons.
5. When the break ends, the two notes go up and the page says "Break over". To focus again, go to Code
   and turn dial 2 a little.

| To | Do this in Code |
|---|---|
| Stop it | Turn dial 2 all the way down, to "Off" |
| Start afresh with another length | Turn dial 2 there and let go |
| Make the break longer or shorter | Turn dial 3, also during the break |

There is no sound while something plays in Jam or Lessons, while Fifthwheel is muted (hold dial 9 and
press pad 8), or in a call in Meet or Slack. Fifthwheel knows about those only with the
[Chrome extension](../fifthwheel/extension/README.md), and not about other calls: mute it there.

## When something is not right

| What you see | What to do |
|---|---|
| The page shows only Jam | Tap Shift to [switch modes](#switch-modes). After an update, reload the page too |
| "MiniLab not found" | Plug it in. Fifthwheel finds it within a few seconds |
| "Fifthwheel is not running" | [Start it](../README.md#play). The page connects again by itself |
| A key makes no sound | It is not a safe note, or in Lessons not the note to play. In Practice every key sounds. The page shows which keys are |
| Something does not stop | [Tap Shift twice](#stop-everything). For a note of the keys, pressing the same key again helps too |
| Pads or keys do the wrong thing after Shift was held | [Go back to memory 1](#switch-modes) of the MiniLab |
| A chord does not stop | Press its pad again. To have chords stop when you let go, tap dial 1 |
| No sound at all | Turn up dials 16 and 10, and check that neither is muted |
| Other apps have sound, but Fifthwheel has none | The sound system (PipeWire) was perhaps started again. [Start Fifthwheel again](../README.md#play) too |
| On a Mac, another instrument sounds too | Quit GarageBand. It hears the MiniLab as well |
| "Equaliser does not work" | The sound is normal meanwhile. Open Effects to read the reason. It may need PipeWire 1.4 and WirePlumber 0.5, or newer, or another sound device. If no app has any sound, WirePlumber may have stopped: log out and in again |
| "Calendar not available" | Fifthwheel tries again by itself, after 1 to 30 minutes. If it stays, copy [the address](#the-next-meeting) again |
| "Not on a Mac" on a dial or pad | That control [does nothing on a Mac](../README.md#on-a-mac) |
| Spotify or a game is very quiet after a call | It comes back 15 seconds after the call, or a minute if Chrome or its extension stopped. If the app was closed, start Fifthwheel and play something in it |
| A dial and its value differ | That is normal after a start or a mode change. They meet again at either end of the dial |
