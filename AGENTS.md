# Working on the static asset publisher

Read the [Civic Source agent guidance](https://github.com/civic-source/.github/blob/b699afd9b60cc6636a0c59a86f7e76d981fbcad8/AGENT-GUIDANCE.md) and the [publication contract](README.md) before changing the publisher.

- Edit the maintained Python consumer and its tests here. Preserve Apache-2.0 for code and the source license for each derived asset. Tracker owns statute acceptance and the canonical reader.
- Treat release metadata, request bodies and archive members as untrusted input. Use the publisher’s existing source, run-attempt, digest, path and resource checks. A request, downloaded file or test passing locally cannot authorize a deployment.
- Use local fixtures for changes to verification or staging. Include a rejected input and a valid control. Preserve failed-stage evidence for reconciliation. Keep credentials, private URLs and raw sensitive data out of fixtures and receipts.
- Run `python3 -m compileall -q publisher tests` and `python3 -m unittest discover -s tests -v`. In the PR, distinguish full archive verification from sampled public readback. Identify any deployment or live readback that still needs verification.
