# Data

The photos are not in this repository.

- **Inspection photos (177)** are customer data. They are never published. The runs and the labels
  name them only by an opaque id.
- **Web photos (339)** are openly licensed photos from Wikimedia Commons and from two Roboflow
  Universe datasets (`vin-detection`, `vin-medium`; CC BY 4.0). `web_photo_credits.csv` gives the
  file name, licence, author and source of each photo. Download a photo from its source to use it.

The tools expect this layout (paths relative to the repository root):

| Path | What |
|---|---|
| `data/vin/inspection/` | Inspection photos (yours) |
| `data/vin/web/` | Web photos |
| `data/vin/web_labels_seed.csv` | Labels: `file,text,kind,confidence,checked_by,note` (the format of `measurements/labels/truth.csv`) |
| `data/vin/split.csv` | The frozen split: `file,group,split` |

`config/acceptance.json` points the scoreboard at `measurements/labels/`. Change `truth_csv` and
`split_csv` there to score your own photos.
