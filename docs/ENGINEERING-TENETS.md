# Engineering tenets

How we work on Fifthwheel, for people and coding agents. It is a small app for one desk, so
these are defaults: break one when there is a good reason, and say so in the pull request.

## 1. Design first

- Read the part of [the design](hld.md) you are about to change before you open the code.
- A change in behaviour updates the design in the same pull request. A wrong design is worse
  than none, because the next person trusts it.
- For a new stage, agree the plan first. A small fix needs no plan.

## 2. Everything goes through a pull request

- `main` takes changes only from pull requests with green CI.
- One topic per pull request, small enough to read in one sitting.
- Say what was checked and what was not.

## 3. Review, then verify the review

- Code and documents get a review before merging. We use Vornik companion reviews.
- Check each finding against the code, a test or the real device before acting on it. Reviews
  can be wrong.
- Fix it or decline it with a reason. Nothing is dropped silently.
- Stop when a round finds nothing new that is real. A one-line fix does not need another round.

## 4. Test where the bug was found

- New behaviour comes with a test. There is no coverage target.
- A bug fix comes with a test that fails without the fix.
- Put that test where the bug showed. If lights went wrong in the running app, test the
  running app with the fake MiniLab, not only one function.
- Tests never touch the user's real sound, microphone or calls.
- Tests cannot judge feel, loudness or lights. Try those on the real MiniLab and write down
  what the player said.

## 5. A check must be able to fail

- Break the thing a new test guards, once, and watch the test go red.
- A missing tool or sound file fails CI. It never skips quietly.
- Report what was examined, not only what was found.

## 6. Keep it simple

- Prefer the plain construct: a function over a class, a loop over a framework.
- Add no option or extension point for a caller that does not exist yet.
- Share code when the same logic appears a third time.

## 7. Safe by default

- When the microphone or camera state is in doubt, choose muted and say so on the page.
- The page and the network can never send commands.
- This repository is public. Keep logs, names, recordings of people and secrets out of it.

## 8. Write for the reader

- Lead with the answer. Use short sentences and plain words.
- Use numbers instead of adjectives, and say where they came from.
- Say each thing once, and link to it.

## 9. Work from the issues

- **The [GitHub issues](https://github.com/grinco/fifthwheel/issues) are the backlog.** Every
  request from the player, idea and bug gets one issue, on the day it comes up. Look for an
  existing one first.
- **Before starting,** list the open issues and pick one. Bugs go before new features, unless
  the player asks for something else.
- **A new request in the middle of work** becomes an issue too. Finish what is in hand first,
  unless the player says it is urgent.
- **Every pull request names its issue** with `Closes #12`, so merging closes it. If only part is
  done, write `Part of #12` and leave it open.
- **Before stopping,** compare the open issues with what was done, and say what is next.
- Issues are public. Tenet 7 applies to them too.
