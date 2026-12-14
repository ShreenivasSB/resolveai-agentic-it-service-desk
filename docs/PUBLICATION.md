# Publication checklist

Use the [V1 release checklist](RELEASE_CHECKLIST.md) for the verified results, exact staging list, private push commands and public visibility gate. The [demo guide](DEMO.md) contains the recording script.

- Publish the application source, tests, demo data definitions, synthetic knowledge articles, labelled datasets and phase reports. Keep generated databases, checkpoint locks, local run traces, virtual environments, model caches and secrets out of the repository.
- MIT is the suggested license for the author's own portfolio code if they want broad reuse. Confirm ownership, third-party terms and the intended attribution before adding an actual license grant.
- Lead with the synthetic VPN and account-approval demos. Link the Phase 4 results alongside the demonstration and explain the difference between a validated action, a reviewer decision and verified recovery.
- Treat container validation as pending until the GitHub Actions jobs run on the published checkout. The Windows dependency snapshot was validated against the installed environment. The Linux image uses the direct requirements file.
