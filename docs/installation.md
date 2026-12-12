# Installation and first run

This guide covers Windows, macOS, and Linux. Lethe requires Python 3.11 or newer and Git. It runs locally: dataset files are read on the machine where the CLI runs.

## 1. Prerequisites

Install Python 3.11+ from https://www.python.org/downloads/ and Git from https://git-scm.com/downloads. On Windows, enable the Python installer option that adds Python to PATH.

Check versions:

**Windows PowerShell or Command Prompt**
~~~powershell
py --version
git --version
~~~

**macOS / Linux**
~~~bash
python3 --version
git --version
~~~

If Python is older than 3.11, install a supported version before continuing.

## 2. Get the source

~~~bash
git clone https://github.com/christopherdikesa/lethe.git
cd lethe
~~~

These commands also work in Windows PowerShell and Command Prompt. If Git is unavailable, download the repository ZIP from GitHub and extract it.

## 3. Create an isolated Python environment

A virtual environment keeps Lethe dependencies separate from other projects.

**Windows PowerShell**
~~~powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
~~~

If PowerShell blocks activation, you do not need to change the machine-wide execution policy. Invoke the virtual environment's Python directly:

~~~powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -e ".[media,ocr,parquet]"
~~~

Alternatively, to activate only in the current PowerShell process, run Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass, then activate again.

**Windows Command Prompt**
~~~bat
py -3.11 -m venv .venv
.venv\Scripts\activate.bat
~~~

**macOS / Linux**
~~~bash
python3.11 -m venv .venv
source .venv/bin/activate
~~~

If python3.11 is not available, use the executable name for your installed Python 3.11+ version. Once the environment is active, upgrade pip:

~~~bash
python -m pip install --upgrade pip
~~~

## 4. Install the features you need

| Install command | Capabilities |
| --- | --- |
| `python -m pip install -e .` | Core CLI, inventory, passport and signature verification. |
| `python -m pip install -e ".[media]"` | Video decoding and image processing. |
| `python -m pip install -e ".[ocr]"` | Offline OCR for text visible in sampled frames. |
| `python -m pip install -e ".[parquet]"` | LeRobot Parquet inspection through PyArrow. |
| `python -m pip install -e ".[timestamp]"` | RFC 3161 timestamp creation and verification (requests, certifi and rfc3161-client). |
| `python -m pip install -e ".[hub]"` | Native Hugging Face Hub dataset download with pinned revisions and file-integrity checks. |
| `python -m pip install -e ".[s3]"` | Version-pinned S3 dataset download and remote/local integrity verification (boto3). |
| `python -m pip install -e ".[media,ocr,parquet]"` | Recommended full local inspection setup. |
| `python -m pip install -e ".[dev,demo,parquet]"` | Contributor setup with tests, linting, demo and Parquet support. |

For complete video, OCR and LeRobot inspection:

~~~bash
python -m pip install -e ".[media,ocr,parquet]"
~~~

OCR and Parquet are optional dependencies. If they are not installed, the corresponding scanner may be unavailable or not run. An unavailable scanner is not a negative finding. If your policy requires complete inspection, install all relevant extras before scanning.

## 5. Confirm installation

~~~bash
lethe version
lethe --help
lethe scan --help
lethe keygen --help
lethe passport create --help
lethe verify --help
lethe passport timestamp --help
lethe passport verify-timestamp --help
~~~

If lethe is not found, activate .venv or invoke the executable directly:

**Windows PowerShell**
~~~powershell
.\.venv\Scripts\lethe.exe --help
~~~

**Windows Command Prompt**
~~~bat
.venv\Scripts\lethe.exe --help
~~~

**macOS / Linux**
~~~bash
.venv/bin/lethe --help
~~~

## 6. Run the synthetic demo

The demo creates a small synthetic video dataset. It confirms that the CLI, media dependencies and output paths work; it is not a benchmark of detector accuracy.

~~~bash
lethe demo ./lethe-demo
lethe inspect ./lethe-demo/dataset
lethe scan ./lethe-demo/dataset --output ./out/report.json --markdown ./out/report.md --html ./out/report.html
~~~

## 7. Inspect your own dataset

Supported inputs in this version:

- **LeRobot Dataset v3**: a directory containing meta/info.json with a v3.x codebase version.
- **Generic video folder**: a directory containing manifest.json with the marker {"lethe_format":"video-folder"}. Supported extensions: MP4, M4V, MOV, MKV, WEBM and AVI.

Start with:

~~~bash
lethe inspect ./path/to/dataset
lethe inventory ./path/to/dataset
~~~

Run a bounded scan:

~~~bash
lethe scan ./path/to/dataset \
  --interval 2 \
  --max-frames 30 \
  --output ./out/report.json \
  --markdown ./out/report.md \
  --html ./out/report.html
~~~

The multiline command above uses POSIX shell continuation. In PowerShell, replace the trailing backslashes with a grave accent; in Command Prompt, use a single line or a caret. The following one-line command works in all shells:

~~~text
lethe scan ./path/to/dataset --interval 2 --max-frames 30 --output ./out/report.json --markdown ./out/report.md --html ./out/report.html
~~~

On Windows, use a path such as C:\datasets\robot-run or .\datasets\robot-run.

### Optional YuNet model

Download the checksum-pinned YuNet model once on a machine with network access:

~~~bash
lethe model download yunet
~~~

The model is stored in the user cache by default. For offline machines, transfer the model file through your approved process and pass --face-model-path. The Haar fallback remains available. Model installation does not guarantee that every face will be detected.

## 8. Download from Hugging Face Hub (optional)

Install the Hub extra and follow [Hugging Face Hub datasets](huggingface-hub.md) to download a public or authenticated dataset at a pinned commit and verify its file metadata.

~~~bash
python -m pip install -e ".[hub]"
lethe hub download lerobot/aloha_sim_insertion_human --revision main --output ./datasets/aloha_sim_insertion_human
~~~

The command prints the resolved immutable commit SHA. Keep it and use it with `lethe hub verify` for later verification.

## 9. Download from S3 (optional)

Install the S3 extra and follow [S3 dataset snapshots](s3-datasets.md). The bucket must have versioning enabled and the AWS identity must be able to list versions and read objects.

~~~bash
python -m pip install -e ".[s3]"
lethe s3 download s3://my-robot-datasets/lerobot/run-001/ --region us-east-1 --output ./datasets/run-001
~~~

Keep the detached `.lethe-s3.json` manifest beside the dataset. Later verification re-reads the exact recorded object versions and compares remote and local content.

## 10. Create and verify a signed Dataset Passport

Generate the key pair once:

~~~bash
lethe keygen --output-dir ./keys
~~~

Lethe prompts for a passphrase and confirmation (minimum 12 characters). The private key is encrypted; the public key is not secret. Back up the private key and its passphrase separately. Do not regenerate the key for every dataset if you need a stable signer key.

Create the passport from the exact dataset and report that were scanned:

~~~bash
lethe passport create ./path/to/dataset \
  --private-key ./keys/lethe-ed25519-private.pem \
  --report ./out/report.json \
  --output ./out/passport.json
~~~

Lethe prompts for the private-key passphrase. To include provider declarations, pass a claims JSON file:

~~~bash
lethe passport create ./path/to/dataset --private-key ./keys/lethe-ed25519-private.pem --report ./out/report.json --claims ./examples/claims.example.json --output ./out/passport.json
~~~

Verify using the public key and the same report:

~~~bash
lethe verify ./out/passport.json ./path/to/dataset \
  --pubkey ./keys/lethe-ed25519-public.pem \
  --report ./out/report.json
~~~

INTACT means the supplied public key validates the signature and the current dataset inventory matches the signed inventory. It does not certify privacy, consent, legality or dataset quality.

**Important:** Keep reports, passports, keys and temporary files outside the dataset directory. If dataset files change after scanning, re-run the scan before creating the passport.

## 11. Platform-specific notes

### Windows

- Use PowerShell or Command Prompt consistently; activation and line continuation syntax differs.
- If OpenCV/ONNX installation fails, update pip and use a supported 64-bit Python 3.11+ build.
- Do not place a plaintext passphrase file in a synced folder or commit it.
- For first validation, use a local disk and check that antivirus or filesystem permissions are not blocking reads.

### macOS

- Use Python 3.11+ from python.org, Homebrew or another trusted distribution.
- On Apple Silicon, prefer a native ARM64 Python environment rather than mixing Intel and ARM packages.
- Some media codecs may not be available in the local PyAV build. Unreadable files must be treated as partial, not as successfully inspected.

### Linux

- Install Python 3.11+ and the runtime/build dependencies required by your distribution.
- Use a virtual environment rather than installing project dependencies globally.
- The media extra uses opencv-python-headless; a desktop display server is not required.
- Restrict access to private-key and passphrase files with OS permissions.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| lethe: command not found | Activate .venv or run the environment executable directly. |
| No module named ... | Install extras with the same Python executable used to create the virtual environment. |
| Video scanner unavailable | Install .[media] and check the file codec/PyAV support. |
| OCR unavailable/not run | Install .[ocr] and ensure OCR mode is not off. |
| Parquet scanner unavailable | Install .[parquet] and confirm the input is LeRobot v3. |
| YuNet unavailable | Run lethe model download yunet or choose --face-model haar. |
| Private-key password error | Use the exact passphrase used at key generation. A lost passphrase cannot be recovered. |
| Passport report mismatch | Re-run scan after the last dataset change and pass the exact report used for passport creation. |
| MODIFIED verification | Compare the current dataset with the version that was inventoried and signed. |

## Reproducibility checklist

Record the Lethe version, Python version, OS/architecture, installed extras, exact scan command, sampling options, face model, OCR/Parquet scanner status, dataset revision/source, inventory digest, and policy file plus its SHA-256 digest.

Reproducible execution is not exhaustive inspection. Preserve the report's actual coverage and limitations when sharing evidence.
