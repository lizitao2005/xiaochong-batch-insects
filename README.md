# Xiaochong Batch Insect Identifier

Batch-upload images to [quarryman.cn/insect](https://quarryman.cn/insect) (Xiaochong / 晓虫) and save structured results as JSON and CSV.

## Requirements

- Python 3.8+
- `requests`, `beautifulsoup4`

```bash
pip install -r requirements.txt
```

## Usage

**Single folder**

```bash
python insect_batch.py path/to/images -o output -r
```

**One image**

```bash
python insect_batch.py moth.jpg -o output
```

**Multiple subfolders** (e.g. `images/folder1`, `images/folder2`, …)

```bash
python insect_batch.py images -o output --all-subfolders -r --exclude done_folder
```

## CLI arguments

```
python insect_batch.py <input> -o <output> [options]
```

| Argument | Required | Default | Description |
|----------|----------|---------|-------------|
| `input` | Yes | — | Path to a single image file or a folder of images. |
| `-o`, `--output` | Yes | — | Output directory. JSON and CSV files are written here. With `--all-subfolders`, each subfolder gets its own `output/<name>/` directory. |
| `-r`, `--recursive` | No | off | Scan subfolders when `input` is a directory (e.g. `images/5.20/crops/*.png`). |
| `--delay` | No | `2` | Seconds to wait **after each image** before uploading the next one. Helps avoid overloading the server. Use `0` for quick tests on a few images only. |
| `--all-subfolders` | No | off | Treat each **direct child folder** of `input` as a separate batch. Example: `images/4.15`, `images/5.20` → `output/4.15/`, `output/5.20/`. |
| `--exclude` | No | (none) | Subfolder names to skip when using `--all-subfolders`. Pass multiple names: `--exclude 6.5 old_run`. |

**Examples**

```bash
# Default 2s delay (recommended for batch runs)
python insect_batch.py images/5.20 -o output/5.20 -r

# Faster test on one file, no wait
python insect_batch.py test.png -o output/test --delay 0

# All subfolders except one already processed
python insect_batch.py images -o output --all-subfolders -r --exclude 6.5 --delay 2
```

## Output

Each run creates:

| File | Description |
|------|-------------|
| `results.json` | Full response per image (species / genus / family top-5) |
| `summary.csv` | One row per image with top-1 predictions |
| `detail.csv` | All top-5 rows (species, genus, family) |

## Notes

- Default delay is **2 seconds** between uploads. Do not scrape aggressively.
- Max file size: **20 MB**. Supported: JPG, PNG, BMP, WEBP, HEIC.
- Small crop images may fail with error `1107` (image too small/large).
- For offline / large-scale use, consider the open-source model: [quarrying-insect-id](https://github.com/quarrying/quarrying-insect-id).

## Disclaimer

This project is not affiliated with quarryman.cn. Use responsibly and respect the website terms of service.

