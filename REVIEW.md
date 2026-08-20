# Reviewing this: ten actions, twenty minutes

If you only have twenty minutes, this page is the whole ask.

Read the ten actions below and tell me where they are wrong. You do not need
to run anything, install anything, or agree with the idea.

## The ten

Stage 1 — Foundations:

1. [Pick a password manager](artifacts/tasks/fdsd.pm.choose.yaml) — 5 min
2. [Install it on your main device](artifacts/tasks/fdsd.pm.install.yaml) — 5 min
3. [Save one login and prove it works](artifacts/tasks/fdsd.pm.first-login.yaml) — 5 min
4. [Turn on automatic security updates](artifacts/tasks/fdsd.updates.automatic.yaml) — 5 min
5. [Start any updates already waiting](artifacts/tasks/fdsd.updates.install-pending.yaml) — 5 min

Stage 2 — Your keys:

6. [Work out which email is your master key](artifacts/tasks/fdsd.email.identify-primary.yaml) — 4 min
7. [Turn on two-factor for that email](artifacts/tasks/fdsd.email.2fa-enable.yaml) — 5 min
8. [Save your recovery codes](artifacts/tasks/fdsd.email.recovery-codes.yaml) — 5 min
9. [Replace SMS codes with an app or key](artifacts/tasks/fdsd.email.2fa-strong-factor.yaml) — 5 min
10. [Prove the second factor actually fires](artifacts/tasks/fdsd.email.2fa-test.yaml) — 4 min

## Four questions

**1. Is any of these secretly longer than five minutes?**
Five minutes is the load-bearing claim. If it is fantasy for any action, the
whole model needs rethinking rather than patching.

Note that *attention* time and *elapsed* time are tracked separately — action 5
is five minutes of a person and potentially an hour of machine, and says so.

**2. Is any verification question ambiguous?**
The worst possible outcome is someone answering "yes" to a check while the
thing is not actually done. That is worse than no check at all, because it
manufactures false confidence.

One of these already bit me. *"Is your computer asking you to restart? If so,
have you restarted?"* is two questions where "no" means both "nothing pending"
and "I ignored it". Rewritten. There are probably others I have not caught.

**3. Is the ordering wrong?**
Each action lists what must come first. For example, saving recovery codes
requires both 2FA being on *and* a working password manager to put them in —
otherwise the advice is "write them down somewhere, good luck".

Does anything here depend on something that realistically comes later? Is
anything gated that should not be?

**4. Would the wording confuse a non-technical reader?**
This is the one I am least able to judge. Everything reads clearly to the
person who wrote it.

## What I am not asking

Not asking you to adopt it, endorse it, host it, or link to it. Not asking for
your time beyond this. If the answer is "this does not work and here is why,"
that is a genuinely useful result and I will say so publicly.

If it *is* useful, it is yours — under whatever licence suits you, with or
without my name on it.

## The one thing I would change first if you say nothing else

Getting it in front of someone non-technical and watching them try it. Not
asking their opinion — watching. Everything else in this repository is
speculation until that happens.
