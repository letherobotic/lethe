# Lethe Studio

## Overview

Lethe Studio is the local, offline review workspace for a Scan Report and optional verified remediation derivatives. This MVP generates a static HTML workspace that can be opened directly in a browser; it does not run a web server or transmit data.

## Generate a workspace

With scan evidence only:

\`\`\`bash
lethe studio ./dataset --report ./out/report.json --output ./out/studio
\`\`\`

With verified remediation previews:

\`\`\`bash
lethe studio ./dataset --report ./out/report.json --remediation-dir ./out/remediated --output ./out/studio
\`\`\`

Open the generated index.html in a browser. The workspace includes scan summary counters, event cards, event category filters, text search, and optional blurred frame previews.

## Privacy and security

- The current dataset inventory must match the Scan Report.
- If remediation previews are attached, the Verification Engine must return VERIFIED before Studio copies them.
- Preview files are copied only after hash verification and are checked again after copying.
- Raw source paths and OCR text are not displayed.
- Event identifiers and file identifiers are escaped before HTML rendering.
- The generated page uses inline CSS and JavaScript and has no remote fonts, scripts, analytics, or network dependencies.
- A restrictive Content Security Policy allows only local images and the page's inline presentation and filter code.
- The output directory must be new and outside the source dataset.

## Current scope

Studio is a static review workspace, not a full video editor or a multi-user web application. It previews only sampled-frame derivatives already produced by Remediation Engine. It does not play or transform source video/audio, provide cloud hosting, or certify privacy compliance.

## Tests

Run: pytest -q tests/test_studio.py
