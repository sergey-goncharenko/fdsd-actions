# Five-minute security actions

An experiment in response to the
[Firewalls Don't Stop Dragons 500th episode campaign](https://fdsd500.com/):
what happens if every piece of security advice is small enough that nobody has
to schedule it?

**One rule: no action may cost more than five minutes of your attention.**
It is enforced, not encouraged — the validator rejects any action that claims
more.

## Try it in thirty seconds

```
pip install pyyaml jsonschema
python tools/runner.py next
```

That prints one thing to do. Not a list, not a score, not a dashboard.

```
====================================================================
  DO THIS NEXT
====================================================================

  Check whether this is already done: Pick a password manager

  Takes: 1 min of your attention
  Stage 1: Foundations

  Why this one: Nearly every later action stores something.
  Deciding once removes a recurring blocker.
```

To see where that action sits in the bigger picture:

```
python tools/runner.py board
```

```
  1. Foundations         2. Your keys           3. Your accounts
  ---------------------- ---------------------- ----------------------
  3/7                    0/5                    0/2

  [x] Pick a password    [ ] Work out which     [-] Write down the
      manager                email address is       five accounts you
                             your master key        would hate to...

  [ ]*Install the        [-] Turn on two-       [-] Turn on two-
      password manager       factor                 factor for one
      on your main...        authentication...      account from y...
```

## Why it is shaped this way

**Because "do you have twenty minutes?" is the wrong question.** People rarely
know how much time they have. They know whether they are willing to do
something small right now. So the tool never asks — every action already fits.

**Because knowing you finished matters as much as finishing.** Every action
carries an explicit check. Where the computer can answer (updates, firewall,
screen lock), it answers. Where only a person can — there is no way to ask
Gmail whether your 2FA is on — it asks one precise yes/no question instead of
leaving you to guess.

**Because splitting things up moves the risk into daylight.** "Save your
recovery codes" used to be step four of five inside a bigger task, which made
it the easiest thing to skip — while being the step that decides whether 2FA
protects you or locks you out of your own life. As its own action, it cannot
be skipped quietly.

## What is here

| Path | What it is |
|---|---|
| [artifacts/tasks/](artifacts/tasks/) | 14 actions, one YAML file each |
| [artifacts/stages.yaml](artifacts/stages.yaml) | The five stages, including the two nobody has written yet |
| [artifacts/schema/](artifacts/schema/) | JSON Schema every action must satisfy |
| [artifacts/volunteers/](artifacts/volunteers/) | Example coverage files (see below) |
| [tools/](tools/) | The runner, the validator, the coverage map |

Each action is a single file that is readable on its own:

```yaml
id: fdsd.email.recovery-codes
stage: { number: 2, name: Your keys }
title: Save your recovery codes where you can find them
effort:
  attention_minutes: 5
prerequisites:
  - fdsd.email.2fa-enable
  - fdsd.pm.first-login
verify:
  - description: The codes can be retrieved from the password manager
    method: manual_confirm
    prompt: >-
      Without looking at the provider's website, can you open your password
      manager and read those recovery codes?
```

The same file renders as printed instructions, drives the checks, and — if
someone wants it — briefs an assistant. One source, several outputs.

## Helping someone else

Once advice is a list of small named things, helping stops being open-ended.
Nobody agrees to "sort out my mother's security." People do agree to
*"help me save my recovery codes — five minutes, on the phone."*

So a volunteer can declare exactly which actions they can help with, and which
they cannot:

```
python tools/coverage.py heatmap
python tools/coverage.py helpers fdsd.email.recovery-codes
```

Three deliberate constraints:

- **No remote access to anyone's device. Ever.** Most actions can be talked
  through over the phone; that is the delivery model.
- **The person asking always makes first contact.** A helper never reaches out
  first, which keeps faith with the one rule every anti-scam campaign teaches.
- **No payment.** Money changes this from neighbourliness into a service, with
  duties of care nobody here is covered for.

The most useful output is the gaps. In the sample data, volunteers cluster
around the interesting actions (2FA, security keys) and nobody covers Windows
Update — which is where a lot of real risk actually sits. That is a precise
recruiting ask instead of a general appeal for help.

## Honest limitations

- **Account settings cannot be checked automatically.** There is no API that
  answers "is 2FA on for this Gmail account", so those checks are questions.
  That is a permanent limit, not a to-do.
- **Fourteen actions is not a curriculum.** Stages 4 and 5 are declared and
  empty on purpose; an unwritten stage is an honest gap, not a finished
  journey.
- **The ordering is one person's judgement** and has not been tested with
  anyone who did not write it.
- **The wording has not met a non-technical reader yet.** That is the next
  thing that should happen to this project, and it matters more than adding
  more actions.
- **Nothing here is a standard.** The board borrows the look of an attack
  matrix, but the meaning is different: these columns are ordered, and position
  means progress.

## Privacy

Everything runs locally. Results are written to `state/` on your own machine
and are never uploaded — a list of what you have *not* yet fixed is sensitive,
and it stays yours. No accounts, no telemetry, no network calls except opening
a settings page you asked it to open.

Commands that change anything are shown to you first and default to *no*.

## Feedback

The useful question is not "is this a good idea" but **"where is this wrong?"**
Specifically:

1. Is any action secretly longer than five minutes?
2. Is any verification question ambiguous, or answerable "yes" when the thing
   is not actually done?
3. Is the ordering wrong — does anything depend on something that comes later?
4. Would any wording confuse someone who does not work in technology?

Issues and pull requests welcome. So is an email saying it is all wrong.

## Credit and licence

The subject matter comes from Carey Parker's
*[Firewalls Don't Stop Dragons](https://firewallsdontstopdragons.com/)* and its
500th-episode campaign. This repository is an independent experiment and is not
affiliated with or endorsed by that project.

macOS update and screen-lock checks are adapted from NIST's
[macOS Security Compliance Project](https://github.com/usnistgov/macos_security)
(CC BY 4.0).

- Actions, schema and documentation: [CC BY 4.0](LICENSE)
- Tools in `tools/`: [MIT](LICENSE-CODE)
