# Community and project participation

Lethe is built in the open. You do not need to be a robotics researcher or an experienced Python maintainer to help.

## Ways to contribute

- **Try it:** run the demo against the synthetic dataset and report confusing steps.
- **Test real formats:** validate supported LeRobot v3 or video-folder workflows using data you are permitted to inspect.
- **Improve docs:** clarify setup, CLI output, privacy coverage, and limitations.
- **Report bugs:** include versions, commands, expected behavior, and a minimal synthetic reproducer.
- **Review designs:** discuss format adapters, evidence semantics, privacy boundaries, and failure modes before implementation.
- **Contribute code:** tests, bug fixes, detector improvements, and format support are welcome.

## Where to start

- [Good first issues](https://github.com/christopherdikesa/lethe/labels/good%20first%20issue)
- [Help wanted](https://github.com/christopherdikesa/lethe/labels/help%20wanted)
- [Open issues](https://github.com/christopherdikesa/lethe/issues)
- [Discussions](https://github.com/christopherdikesa/lethe/discussions)
- [Contribution guide](../CONTRIBUTING.md)
- [Security policy](../SECURITY.md)

If a label or Discussions page is not yet enabled on the repository, use the Issues page and mention that you are looking for a first contribution.

## Project principles

1. Local-first by default. Dataset contents should not need to leave the machine.
2. Evidence over claims. Reports describe what was actually inspected.
3. Explicit coverage. Sampling, unsupported formats, caps, and skipped modalities must remain visible.
4. Reproducibility. Deterministic behavior and tests matter.
5. Honest limitations. A signature verifies signed bytes and claims; it does not prove that a dataset is lawful, representative, private, or truthful.

## Before opening a pull request

Read [CONTRIBUTING.md](../CONTRIBUTING.md), keep changes focused, add tests, and explain how you verified the behavior.
