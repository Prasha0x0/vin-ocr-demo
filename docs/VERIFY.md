# Verify it yourself

What you can check with the files in this repository:

- every number of the scoreboard, made again from the published answers and times of every run;
- the reader's answers on the 68 Wikimedia Commons photos (18 of them are in the test split);
- that the `lambda:7cfa5350` (and `latest`) image is the measured image, byte for byte;
- that the `1.1.0` image, or your own build, reads those photos as the measured engine did;
- that no customer data is in the repository.

What you must take on trust: the times themselves (they come from the timing machine), the answers
on the 177 inspection photos (redacted), the real AWS table of the original baseline and the dev
rows of [RESULTS.md](RESULTS.md).

## Make the scoreboard again from the published runs

Run this from the repository root (Python 3.10 or later, no packages, a few minutes):

```bash
python3 tools/scoreboard.py --auto --check --report /tmp/SCOREBOARD.md
diff <(sed "s#$(pwd -P)/##g" /tmp/SCOREBOARD.md) SCOREBOARD.md && echo "same as SCOREBOARD.md"
```

The scoreboard writes the full paths of your folders, so `sed` removes your folder name first.
Every line must then be the same, and the command prints `same as SCOREBOARD.md`.

## Read the public photos

68 of the web photos are on Wikimedia Commons. `tools/web_photos.py` downloads them (one request a
second, about 3 minutes) and scores the reader's answers against the published labels:

```bash
python3 tools/web_photos.py download photos

# Read them with the Lambda image ...
docker run --rm -v "$PWD:/w" --entrypoint sh ghcr.io/prasha0x0/vin-ocr-demo/lambda:7cfa5350 \
  -c '/var/runtime/bootstrap --batch /w/photos/*.jpg' > my_results.jsonl
# ... or with your own build (BUILD.md, step 1)
extract/vin/rs/target/release/vinread --batch photos/*.jpg > my_results.jsonl

python3 tools/web_photos.py score my_results.jsonl
```

The score prints the exact rate for all 68 photos and for the test split, then each photo that is
not exact. With the engine of this repository (and with the measured image) the first lines are:

```
 all: 68 labelled web photos, exact 39 (57.4%), confidently wrong 0 (0.0%)
test: 18 labelled web photos, exact 10 (55.6%), confidently wrong 0 (0.0%)
```

These 68 photos are the hardest part of the set (old engine and machine plates with short serials),
so the rate is lower than on all photos. Compare with the published run on the same photos:

```bash
python3 tools/web_photos.py score measurements/runs/standin-fc-cand-7cfa5350-1769/results.jsonl --only photos
```

The published run reads 42 of the 68 exactly (61.8%). Your copies come from the Commons API and are
1,600 px wide. The benchmark's copies had a long side of at most 1,600 px, so the upright photos
differ in size, and a few answers differ. The other 271 web photos come from two Roboflow Universe
datasets. Their links are in `data/web_photo_credits.csv`.

## Check that the images are the measured engine

Every run of the reader records the digest of the image that it measured:

```bash
grep -h '"image_id"' measurements/runs/standin-fc-cand-7cfa5350-*/run.json | sort | uniq -c
```

It prints one line: all 14 runs measured the image
`sha256:70f1e0107ecc05a9e46edefffcbc83523a3051b15e7cb4d9e60bc7f4934d5e9d`. The tags `7cfa5350` and
`latest` of the `lambda` image have that digest. Pull the image by its digest:

```bash
docker pull ghcr.io/prasha0x0/vin-ocr-demo/lambda@sha256:70f1e0107ecc05a9e46edefffcbc83523a3051b15e7cb4d9e60bc7f4934d5e9d
```

Docker checks every byte against the digest, so you get exactly the measured image.
`docker buildx imagetools inspect ghcr.io/prasha0x0/vin-ocr-demo/lambda:7cfa5350` shows the digest
of the tag without a download.

The tag `7cfa5350` is the hash of the engine's sources when they were measured. The sources in this
repository differ from them only in comments (the names of internal machines and files are
replaced), so their hash is different. Two checks link this repository to the measured engine.

First, GitHub Actions built the `1.1.0` images from this repository, and GitHub signed a record of
each build: the repository, the commit and the build file. Check it with the
[GitHub CLI](https://cli.github.com/) (after `gh auth login`):

```bash
gh attestation verify oci://ghcr.io/prasha0x0/vin-ocr-demo/lambda:1.1.0 --repo Prasha0x0/vin-ocr-demo
```

It exits with status 0 and reports that the verification succeeded. Add `--format json` to see the
signed record (the tag `v1.1.0`, its commit and `images.yml`). Use `web` in place of `lambda` to
check the demo image. The other tags were pushed by hand and have no signed record.

Second, the `1.1.0` image (and your own build) reads the 68 public photos as the measured image did:
39 of 68 exact, 10 of 18 in the test split. Before publication, the `1.1.0` image and the measured
image gave the same file name, text, status and reason on each of the 68 photos.

## Check that no customer data is published

The inspection photos (177) are customer data. They are not in this repository, and no text read
from them is in it. You can check this:

```bash
git ls-files | grep -iE '\.(jpe?g|png|heic|bmp)$'          # only assets/demo.jpg
grep -c '^inspection/' measurements/labels/truth.csv         # 177 rows, opaque ids
grep '^inspection/' measurements/labels/truth.csv | cut -d, -f2 | sort | uniq -c   # only XXXXXXXXXXXX, ? or empty
grep -c '"redacted": true' measurements/runs/standin-fc-cand-7cfa5350-1769/results.jsonl   # 181: every call on an inspection photo (177 photos; 4 were sent twice, for the cold starts)
```

In each run, an inspection photo has an opaque id (`inspection/insp_<hash>.jpg`). Its answer is a
stand-in value that gives the same scoreboard result (exact, within one edit, wrong or none) against
the stand-in label `XXXXXXXXXXXX`. Times, memory, status and kind are kept. The texts read from the
photo, the candidates and the reason are removed.
