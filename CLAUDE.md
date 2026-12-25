# Working on Fifthwheel

Follow [the engineering tenets](docs/ENGINEERING-TENETS.md):

@docs/ENGINEERING-TENETS.md

- The design is in [docs/hld.md](docs/hld.md). Section 8 lists the stages and the MiniLab's
  messages.
- Start with the backlog: `gh issue list`. Pick an issue from it, and turn every new request, idea
  or bug into an issue before working on it (tenet 9).
- A change in what the player can do updates [the guide](docs/GUIDE.md) in the same pull request.
- Work on a branch and open a pull request that says `Closes #<issue>`, or `Part of #<issue>`
  if some of it is left. Never push to `main`.
- Before each commit:
  `uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest`
- Never change the user's real volume, microphone or mute in a test.
- When testing lights by hand, ask whether a light matches its card, not which colour it is.
